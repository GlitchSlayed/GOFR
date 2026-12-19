// SPDX-License-Identifier: MIT
//! Bounded, explicit protocol. The worker owns no GTK objects.
use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};

pub const LOCALES: &[&str] = &["en_US.UTF-8", "en_GB.UTF-8", "de_DE.UTF-8", "es_ES.UTF-8", "fr_FR.UTF-8"];
pub const LAYOUTS: &[&str] = &["us", "gb", "de", "es", "fr"];
pub const ZONES: &[&str] = &[
    "UTC", "America/New_York", "America/Chicago", "America/Denver",
    "America/Los_Angeles", "Europe/London", "Europe/Berlin",
    "Asia/Kolkata", "Asia/Tokyo", "Australia/Sydney",
];

#[derive(Debug, Deserialize, Clone)]
pub struct Target {
    pub token: String,
    pub path: String,
    pub serial: String,
    pub size: u64,
}

impl Target {
    pub fn description(&self) -> String {
        format!("{}  ·  {} GiB  ·  {}", self.path, self.size >> 30, self.serial)
    }
}

#[derive(Serialize)]
pub struct Request<'a> {
    pub token: &'a str,
    pub serial: &'a str,
    pub name: &'a str,
    pub secret: &'a str,
    pub locale: &'a str,
    pub layout: &'a str,
    pub zone: &'a str,
    pub consent: bool,
}

// Never put the secret into Debug, argv, a state file, a log, or a Relm message.
pub struct Payload(pub Vec<u8>);
impl Drop for Payload {
    fn drop(&mut self) {
        self.0.fill(0);
    }
}

pub fn account_valid(name: &str, password: &str, repeat: &str) -> bool {
    (1..=31).contains(&name.len())
        && name.as_bytes()[0].is_ascii_lowercase()
        && name.bytes().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'_')
        && !matches!(name, "root" | "gofr" | "live" | "daemon" | "nobody")
        && (12..=128).contains(&password.chars().count())
        && !password.trim().is_empty()
        && !password.chars().any(|c| c == ':' || c.is_control())
        && password == repeat
}

fn helper(verb: &str) -> Command {
    let mut cmd = Command::new("/usr/bin/pkexec");
    cmd.args(["--disable-internal-agent", "/usr/libexec/gofr-deploy", verb]);
    cmd.stderr(Stdio::null());
    cmd
}

fn reason(s: &str) -> &'static str {
    match s {
        "no-target" => "Use one blank 32–512 GiB virtio disk with a GOFR-TEST- serial. Existing data, partitions and other disks are not supported.",
        "not-blank" => "The virtual disk contains data. Attach a fresh, empty image.",
        "no-space" => "The target is too small for this build and its recovery space.",
        "vm-only" | "live-only" => "Installation is limited to this live image inside QEMU. You can still explore the desktop.",
        "changed-drive" => "The target changed. Check the virtual drive and restart the installer.",
        "username" => "Choose another account name. This one is invalid or already exists.",
        "password" => "Use a matching password with 12–128 printable characters and no colon.",
        "media" => "The system payload could not be verified. Rebuild the live image.",
        "secure-boot" => "This test image cannot establish a Secure Boot trust chain.",
        "firmware" => "Firmware setup was not verified. Check the VM boot entries.",
        "tools" => "This build is missing an installation tool.",
        _ => "The installer could not verify this step. Review the VM and boot media before retrying.",
    }
}

pub fn probe(preview: bool) -> Result<Target, &'static str> {
    if preview {
        return Ok(Target { token: "preview".into(), path: "Sample disk".into(),
                           serial: "GOFR-TEST-01".into(), size: 48 << 30 });
    }
    let result = helper("probe").output().map_err(|_| reason("tools"))?;
    let msg: serde_json::Value = serde_json::from_slice(&result.stdout)
        .map_err(|_| reason("backend"))?;
    if !result.status.success() || msg["event"] != "target" {
        return Err(reason(msg["reason"].as_str().unwrap_or_default()));
    }
    serde_json::from_value(msg).map_err(|_| reason("backend"))
}

pub fn deploy(payload: Payload, progress: impl Fn(&'static str)) -> Result<(), &'static str> {
    let mut proc = helper("install")
        .stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(|_| reason("tools"))?;
    let written = proc.stdin.take().expect("piped input").write_all(&payload.0);
    drop(payload);
    let reader = BufReader::new(proc.stdout.take().expect("piped output"));
    let mut done = false;
    let mut failure = None;
    for line in reader.lines() {
        let Ok(line) = line else { failure = Some(reason("backend")); break };
        let Ok(msg) = serde_json::from_str::<serde_json::Value>(&line) else {
            failure = Some(reason("backend"));
            continue;
        };
        match msg["event"].as_str() {
            Some("checking") => progress("Verifying the payload and checking every block of the test disk"),
            Some("partitioning") => progress("Creating the EFI and Btrfs filesystems"),
            Some("copying") => progress("Installing GOFR and your account"),
            Some("boot") => progress("Building your unified kernel image"),
            Some("firmware") => progress("Registering systemd-boot in the VM"),
            Some("done") => done = true,
            _ => failure = Some(reason(msg["reason"].as_str().unwrap_or_default())),
        }
    }
    let ok = proc.wait().map(|status| status.success()).unwrap_or(false);
    if let Some(e) = failure { return Err(e); }
    if written.is_ok() && done && ok { Ok(()) } else { Err(reason("backend")) }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn account_contract() {
        let good = "A phrase here!";
        assert!(account_valid("v_01", good, good));
        for name in ["", "9invalid", "-option", "root", "me/you", "a\nb"] {
            assert!(!account_valid(name, good, good));
        }
        for pw in ["short", "        \t       ", "a:b cdefghijkl", "123456789012\n"] {
            assert!(!account_valid("user", pw, pw));
        }
        assert!(!account_valid("user", good, "other"));
    }
    #[test]
    fn preview_cannot_be_an_actual_target() {
        let t = probe(true).unwrap();
        assert!(!t.path.starts_with("/dev/"));
        assert_eq!(t.token, "preview");
    }
}
