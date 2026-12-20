// SPDX-License-Identifier: MIT
//! Bounded, explicit protocol. The worker owns no GTK objects.
use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};

include!(concat!(env!("OUT_DIR"), "/choices.rs"));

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
pub struct Selection<'a> {
    pub token: &'a str,
    pub serial: &'a str,
    pub name: &'a str,
    pub locale: &'a str,
    pub layout: &'a str,
    pub zone: &'a str,
}

#[derive(Serialize)]
pub struct Request<'a> {
    #[serde(flatten)]
    pub selection: Selection<'a>,
    pub ticket: &'a str,
    pub secret: &'a str,
    pub consent: bool,
}

#[derive(Deserialize)]
pub struct Review {
    pub ticket: String,
    pub kernel: String,
    pub unpacked: u64,
}

impl std::fmt::Debug for Review {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Review").field("kernel", &self.kernel).finish_non_exhaustive()
    }
}

#[derive(Debug, Clone, Copy)]
pub struct Update {
    pub label: &'static str,
    pub fraction: Option<f64>,
}

#[derive(Debug)]
pub struct Failure {
    pub message: &'static str,
    pub may_have_written: bool,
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
        "busy" => "Another installer operation is active. Wait for it to finish, then check again.",
        "new-review" => "The review expired or changed. Check the drive and review your choices again.",
        "auth" => "Permission was not granted. Check the live session and its authorization agent.",
        "partitions" => "The new partition layout did not match the reviewed sizes and filesystem types.",
        "uki-cli" => "This live image needs RustyUKI with guarded kernel updates. Use rebuilt media.",
        "boot-manager" | "uki" => "The boot files did not pass verification. Do not boot from this disk.",
        "locale" => "Select a language, keyboard and time zone offered by this build.",
        "tools" => "This build is missing an installation tool.",
        _ => "The installer could not verify this step. Review the VM and boot media before retrying.",
    }
}

fn read_reply(output: std::process::Output, event: &str) -> Result<serde_json::Value, &'static str> {
    if matches!(output.status.code(), Some(126 | 127)) {
        return Err(reason("auth"));
    }
    let msg: serde_json::Value = serde_json::from_slice(&output.stdout)
        .map_err(|_| reason("backend"))?;
    if !output.status.success() || msg["event"] != event {
        return Err(reason(msg["reason"].as_str().unwrap_or_default()));
    }
    Ok(msg)
}

pub fn probe(preview: bool) -> Result<Target, &'static str> {
    if preview {
        return Ok(Target { token: "preview".into(), path: "Sample disk".into(),
                           serial: "GOFR-TEST-01".into(), size: 48 << 30 });
    }
    let output = helper("probe").stdin(Stdio::null()).output().map_err(|_| reason("tools"))?;
    serde_json::from_value(read_reply(output, "target")?).map_err(|_| reason("backend"))
}

pub fn review(preview: bool, selection: Vec<u8>) -> Result<Review, &'static str> {
    if preview {
        return Ok(Review { ticket: "preview".into(), kernel: "sample kernel".into(),
                           unpacked: 8 << 30 });
    }
    let mut proc = helper("review").stdin(Stdio::piped()).stdout(Stdio::piped())
        .spawn().map_err(|_| reason("tools"))?;
    let sent = proc.stdin.take().expect("piped input").write_all(&selection);
    let result = proc.wait_with_output().map_err(|_| reason("backend"))?;
    let msg = read_reply(result, "reviewed")?;
    let data: Review = serde_json::from_value(msg).map_err(|_| reason("backend"))?;
    if sent.is_err() || data.unpacked == 0 || data.kernel.is_empty() ||
       data.ticket.len() != 64 || !data.ticket.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(reason("backend"));
    }
    Ok(data)
}

const STEPS: [(&str, &str); 6] = [
    ("checking", "Verifying the installer and test drive"),
    ("partitioning", "Creating the EFI and Btrfs filesystems"),
    ("copying", "Installing GOFR and your account"),
    ("boot", "Building and verifying the unified kernel image"),
    ("firmware", "Registering systemd-boot in the VM"),
    ("done", "Installation verified"),
];

/// A closed, ordered state machine. Never show success based on EOF, a single
/// 'done' event, or an exit status by itself. Unknown failures are conservative.
#[derive(Default)]
struct Stream {
    next: usize,
    part: usize,
    counts: [u64; 2],
    totals: [u64; 2],
}

impl Stream {
    fn parse(&mut self, line: &str) -> Result<Update, Failure> {
        let malformed = || Failure { message: reason("backend"), may_have_written: true };
        let msg: serde_json::Value = serde_json::from_str(line).map_err(|_| malformed())?;
        let event = msg["event"].as_str().ok_or_else(malformed)?;
        if event == "error" {
            return Err(Failure {
                message: reason(msg["reason"].as_str().unwrap_or_default()),
                may_have_written: self.next >= 2 || msg["writes_started"].as_bool() != Some(false),
            });
        }
        if event == "progress" && self.next == 1 {
            let (i, label) = match msg["part"].as_str() {
                Some("media") => (0, "Checking the installation image"),
                Some("blank") => (1, "Reading the entire drive to make sure it is empty"),
                _ => return Err(malformed()),
            };
            let n = msg["completed"].as_u64().ok_or_else(malformed)?;
            let total = msg["total"].as_u64().ok_or_else(malformed)?;
            if i < self.part || n <= self.counts[i] || n > total ||
               (self.totals[i] != 0 && self.totals[i] != total) ||
               (i == 1 && (self.totals[0] == 0 || self.counts[0] != self.totals[0])) {
                return Err(malformed());
            }
            self.part = i;
            self.counts[i] = n;
            self.totals[i] = total;
            return Ok(Update { label, fraction: Some(n as f64 / total as f64) });
        }
        let &(expected, label) = STEPS.get(self.next).ok_or_else(malformed)?;
        if event != expected || (self.next == 1 &&
           (self.part != 1 || self.counts != self.totals)) {
            return Err(malformed());
        }
        self.next += 1;
        Ok(Update { label, fraction: None })
    }
}

pub fn deploy(payload: Payload, progress: impl Fn(Update)) -> Result<(), Failure> {
    let mut proc = helper("install").stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()
        .map_err(|_| Failure { message: reason("tools"), may_have_written: false })?;
    let written = proc.stdin.take().expect("piped input").write_all(&payload.0);
    drop(payload);
    let mut stream = Stream::default();
    let mut failure = None;
    let reader = BufReader::new(proc.stdout.take().expect("piped output"));
    for line in reader.lines() {
        // Drain even after errors: a helper working on filesystems must not
        // receive SIGPIPE or block in a full pipe simply because the UI failed.
        if failure.is_some() { continue; }
        match line {
            Ok(s) => match stream.parse(&s) {
                Ok(update) => progress(update),
                Err(e) => failure = Some(e),
            },
            Err(_) => {
                failure = Some(Failure { message: reason("backend"), may_have_written: true });
                break;
            }
        }
    }
    let status = proc.wait().map_err(|_| Failure { message: reason("backend"), may_have_written: true })?;
    if let Some(e) = failure { return Err(e); }
    if written.is_ok() && stream.next == STEPS.len() && status.success() { return Ok(()); }
    let denied = stream.next == 0 && matches!(status.code(), Some(126 | 127));
    Err(Failure { message: reason(if denied { "auth" } else { "backend" }), may_have_written: !denied })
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

    #[test]
    fn review_serializes_no_secret_or_device_path() {
        let selection = Selection { token: "cookie", serial: "GOFR-TEST-01", name: "person",
                                    locale: LOCALES[0], layout: LAYOUTS[0], zone: ZONES[0] };
        let public = serde_json::to_value(&selection).unwrap();
        assert_eq!(public.as_object().unwrap().len(), 6);
        assert!(public.get("secret").is_none() && public.get("path").is_none());
        let request = Request { selection, secret: "mock data only", ticket: "one use", consent: true };
        let commit = serde_json::to_value(request).unwrap();
        assert_eq!(commit.as_object().unwrap().len(), 9);
        assert_eq!(commit["name"], "person");
        assert_eq!(commit["ticket"], "one use");
    }

    fn progress(part: &str, completed: u64) -> String {
        serde_json::json!({"event":"progress","part":part,"completed":completed,"total":10}).to_string()
    }

    #[test]
    fn stream_requires_all_stages_and_monotone_bytes() {
        let mut stream = Stream::default();
        assert!(stream.parse(r#"{"event":"done"}"#).is_err());
        stream.parse(r#"{"event":"checking"}"#).unwrap();
        assert!(stream.parse(&progress("blank", 2)).is_err());
        assert_eq!(stream.parse(&progress("media", 5)).unwrap().fraction, Some(0.5));
        assert!(stream.parse(&progress("media", 4)).is_err());
        assert!(stream.parse(&progress("media", 11)).is_err());
        stream.parse(&progress("media", 10)).unwrap();
        stream.parse(&progress("blank", 10)).unwrap();
        for (event, _) in STEPS.iter().skip(1) {
            stream.parse(&serde_json::json!({"event":event}).to_string()).unwrap();
        }
        assert_eq!(stream.next, STEPS.len());
        assert!(stream.parse(r#"{"event":"done"}"#).is_err());
    }

    #[test]
    fn retry_is_allowed_only_before_writes() {
        let mut stream = Stream::default();
        let e = r#"{"event":"error","reason":"new-review","writes_started":false}"#;
        assert!(!stream.parse(e).unwrap_err().may_have_written);
        assert!(stream.parse("broken").unwrap_err().may_have_written);
        stream.next = 2;
        assert!(stream.parse(e).unwrap_err().may_have_written);
    }
}
