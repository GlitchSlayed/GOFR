/// Hash the artifact with Fedora's SHA-256 utility. Feed the open file as stdin:
/// no shell, filename parsing, or dependence on the caller's PATH.
pub fn compute_file_sha256(path: &Path) -> Result<String> {
    use std::process::{Command, Stdio};
    let output = Command::new("/usr/bin/sha256sum")
        .stdin(Stdio::from(File::open(path)?))
        .output()
        .context("cannot run sha256sum")?;
    if !output.status.success() {
        bail!("could not hash the UKI");
    }
    let text = std::str::from_utf8(&output.stdout)?;
    let hex = text.strip_suffix("  -\n").context("invalid SHA-256 output")?;
    if hex.len() != 64 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        bail!("invalid SHA-256 digest");
    }
    Ok(hex.to_ascii_lowercase())
}

#[cfg(test)]
mod gofr_digest_tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn known_answers() {
        let mut temp = tempfile::NamedTempFile::new().unwrap();
        assert_eq!(compute_file_sha256(temp.path()).unwrap(),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        temp.write_all(b"abc").unwrap();
        temp.flush().unwrap();
        assert_eq!(compute_file_sha256(temp.path()).unwrap(),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }
}
