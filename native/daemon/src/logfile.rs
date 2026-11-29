//! The log file of the daemon, with a size limit.
//!
//! When the next line makes the file larger than the limit, the writer clears the file and continues at its start. The writer clears the file in place and does not make a new file. Thus on macOS, the file stays the property of the user, also when the daemon runs as root.

use std::fs::{File, OpenOptions};
use std::io::{self, Seek, SeekFrom, Write};
use std::path::Path;

/// The maximum size of the log file.
pub const LIMIT: u64 = 10 * 1024 * 1024;

pub struct LogFile {
    file: File,
    size: u64,
    limit: u64,
}

impl LogFile {
    /// Open `path` to add lines at its end. Create the file and its directory if they do not exist.
    pub fn open(path: &Path, limit: u64) -> io::Result<Self> {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)?;
        }
        // Not in append mode: on Windows, a file in append mode cannot be cut to zero. The daemon is the only writer, so the code puts the cursor at the end one time.
        let mut file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(false)
            .open(path)?;
        let size = file.seek(SeekFrom::End(0))?;
        Ok(Self { file, size, limit })
    }

    fn clear(&mut self) -> io::Result<()> {
        self.file.set_len(0)?;
        self.file.seek(SeekFrom::Start(0))?;
        self.size = 0;
        let note = format!(
            "The log reached {} bytes. seltund cleared it.\n",
            self.limit
        );
        self.file.write_all(note.as_bytes())?;
        self.size = note.len() as u64;
        Ok(())
    }
}

impl Write for LogFile {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.size + buf.len() as u64 > self.limit {
            self.clear()?;
        }
        let written = self.file.write(buf)?;
        self.size += written as u64;
        Ok(written)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.file.flush()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn full_file_is_cleared_and_continues() {
        let dir = std::env::temp_dir().join("seltun-logfile");
        let path = dir.join("seltund.log");
        let _ = std::fs::remove_file(&path);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(&path, vec![b'#'; 90]).unwrap();

        let mut log = LogFile::open(&path, 100).unwrap();
        log.write_all(b"12345\n").unwrap();
        assert_eq!(std::fs::metadata(&path).unwrap().len(), 96);
        log.write_all(b"next line\n").unwrap();

        let text = std::fs::read_to_string(&path).unwrap();
        assert!(text.starts_with("The log reached 100 bytes."));
        assert!(text.ends_with("next line\n"));
        assert!(!text.contains('#'));
    }
}
