// SPDX-License-Identifier: MIT
mod client;

use client::{LAYOUTS, LOCALES, Payload, Request, Selection, Target, ZONES};
use relm4::{adw, adw::prelude::*, gtk, ComponentParts, ComponentSender, RelmApp, SimpleComponent};
use std::{cell::Cell, path::Path, rc::Rc, thread};

#[derive(Copy, Clone, Debug, PartialEq, Eq)]
enum Page { Hello, Region, Storage, Account, Review, Installing, End }

impl Page {
    fn id(self) -> &'static str {
        match self {
            Self::Hello => "hello", Self::Region => "region", Self::Storage => "storage",
            Self::Account => "account", Self::Review => "review",
            Self::Installing => "installing", Self::End => "end",
        }
    }
}

#[derive(Debug)]
enum Msg {
    Next,
    Back,
    Scan,
    Scanned(Result<Target, &'static str>),
    Reviewed(Result<client::Review, &'static str>),
    Edited,
    Progress(client::Update),
    Complete(Result<(), client::Failure>),
}

struct Fields {
    locale: adw::ComboRow,
    layout: adw::ComboRow,
    zone: adw::ComboRow,
    name: adw::EntryRow,
    password: adw::PasswordEntryRow,
    repeat: adw::PasswordEntryRow,
    confirm: adw::EntryRow,
}

impl Fields {
    fn region(&self) -> (&'static str, &'static str, &'static str) {
        (LOCALES[self.locale.selected() as usize], LAYOUTS[self.layout.selected() as usize],
         ZONES[self.zone.selected() as usize])
    }
    fn selection<'a>(&self, drive: &'a Target, name: &'a str) -> Selection<'a> {
        let (locale, layout, zone) = self.region();
        Selection { token: &drive.token, serial: &drive.serial, name, locale, layout, zone }
    }
    fn clear_password(&self) {
        self.password.set_text("");
        self.repeat.set_text("");
    }
}

struct Wizard {
    preview: bool,
    page: Page,
    fields: Fields,
    drive: Option<Target>,
    scanning: bool,
    reviewing: bool,
    review: Option<client::Review>,
    fraction: Option<f64>,
    retry: bool,
    message: &'static str,
    success: bool,
    locked: Rc<Cell<bool>>,
}

struct Ui {
    root: adw::ApplicationWindow,
    stack: gtk::Stack,
    scroll: gtk::ScrolledWindow,
    drive: gtk::Label,
    summary: gtk::Label,
    notice: gtk::Label,
    step: gtk::Label,
    scan: gtk::Button,
    next: gtk::Button,
    back: gtk::Button,
    spinner: gtk::Spinner,
    meter: gtk::ProgressBar,
    guidance: gtk::Label,
    result: gtk::Label,
    result_icon: gtk::Image,
}

fn label(text: &str) -> gtk::Label {
    gtk::Label::builder().label(text).wrap(true).xalign(0.0).build()
}

fn choice(title: &str, items: &[&str]) -> adw::ComboRow {
    adw::ComboRow::builder().title(title).model(&gtk::StringList::new(items)).build()
}

fn pane(stack: &gtk::Stack, page: Page, title: &str, body: &str) -> gtk::Box {
    let pane = gtk::Box::new(gtk::Orientation::Vertical, 16);
    let heading = label(title);
    heading.add_css_class("title-1");
    pane.append(&heading);
    let desc = label(body);
    desc.add_css_class("body");
    pane.append(&desc);
    stack.add_named(&pane, Some(page.id()));
    pane
}

fn button(text: &str, sender: &ComponentSender<Wizard>, msg: fn() -> Msg) -> gtk::Button {
    let b = gtk::Button::with_label(text);
    let out = sender.input_sender().clone();
    b.connect_clicked(move |_| { let _ = out.send(msg()); });
    b
}

fn setup(root: &adw::ApplicationWindow, sender: &ComponentSender<Wizard>,
         preview: bool, locked: Rc<Cell<bool>>) -> (Ui, Fields) {
    let view = adw::ToolbarView::new();
    let bar = adw::HeaderBar::new();
    let step = label("");
    bar.set_title_widget(Some(&step));
    view.add_top_bar(&bar);
    let back = button("Back", sender, || Msg::Back);
    bar.pack_start(&back);
    let column = gtk::Box::new(gtk::Orientation::Vertical, 20);
    column.set_valign(gtk::Align::Center);
    column.set_margin_top(22);
    column.set_margin_bottom(22);
    column.set_margin_start(24);
    column.set_margin_end(24);
    let stack = gtk::Stack::new();
    stack.set_vhomogeneous(false);
    stack.set_hhomogeneous(false);
    stack.set_transition_type(gtk::StackTransitionType::Crossfade);
    column.append(&stack);
    let notice = label("");
    notice.add_css_class("caption");
    column.append(&notice);
    let clamp = adw::Clamp::builder().maximum_size(600).child(&column).build();
    let scroll = gtk::ScrolledWindow::builder().child(&clamp)
        .hscrollbar_policy(gtk::PolicyType::Never).vexpand(true).build();
    view.set_content(Some(&scroll));
    let next = button("", sender, || Msg::Next);
    next.add_css_class("suggested-action");
    next.add_css_class("pill");
    next.set_halign(gtk::Align::Center);
    next.set_margin_top(10);
    next.set_margin_bottom(16);
    view.add_bottom_bar(&next);
    root.set_content(Some(&view));
    root.connect_close_request(move |_| if locked.get() {
        gtk::glib::Propagation::Stop
    } else {
        gtk::glib::Propagation::Proceed
    });

    let home = pane(&stack, Page::Hello, "Make yourself at home",
        "You’re trying Strata Shell. Your changes here disappear when you restart. Close this window to explore, then open Install GOFR from Activities when you’re ready.");
    let mark = gtk::Image::from_icon_name(if preview { "drive-harddisk-symbolic" }
        else { "io.github.glitchslayed.GofrInstaller" });
    mark.set_pixel_size(86);
    mark.set_halign(gtk::Align::Start);
    home.prepend(&mark);
    let card = adw::PreferencesGroup::new();
    for (title, detail) in [
        ("A normal, writable workstation", "Manage packages with DNF. Your home and system use separate Btrfs subvolumes."),
        ("Choose your boot route later", "Start with systemd-boot. Welcome can trial a direct UKI after you sign in."),
    ] {
        let row = adw::ActionRow::builder().title(title).subtitle(detail).build();
        card.add(&row);
    }
    home.append(&card);
    if !preview {
        let welcome = gtk::Button::with_label("Open Welcome to GOFR");
        welcome.set_halign(gtk::Align::Start);
        welcome.connect_clicked(|b| {
            match std::process::Command::new("/usr/bin/gofr-welcome").spawn() {
                Ok(mut child) => { thread::spawn(move || { let _ = child.wait(); }); }
                Err(_) => b.set_label("Could not open Welcome. Try again."),
            }
        });
        home.append(&welcome);
    }
    let hint = label(if preview { "Preview only. This window cannot contact the installer service." }
        else { "Test build · Installation requires one empty, tagged virtual drive. Physical drives are disabled." });
    hint.add_css_class("dim-label");
    home.append(&hint);

    let region = pane(&stack, Page::Region, "Language and region",
        "These choices apply to the installed system. The live session stays as it is.");
    let group = adw::PreferencesGroup::new();
    let locale = choice("Language", &["English (US)", "English (UK)", "Deutsch", "Español", "Français"]);
    let layout = choice("Keyboard", &["US", "British", "German", "Spanish", "French"]);
    let zone = choice("Time zone", ZONES);
    group.add(&locale);
    group.add(&layout);
    group.add(&zone);
    region.append(&group);

    let storage = pane(&stack, Page::Storage, "Check the destination",
        "Only an empty QEMU test drive is eligible. This installer never reuses an existing partition or resizes a Windows volume.");
    let drive = label("");
    drive.add_css_class("heading");
    storage.append(&drive);
    let scan = button("Check again", sender, || Msg::Scan);
    scan.set_halign(gtk::Align::Start);
    storage.append(&scan);
    storage.append(&label("4 GiB · EFI system partition\nRemaining space · Writable Btrfs, / and /home\nNo disk encryption in this test build."));

    let account = pane(&stack, Page::Account, "Create your account",
        "The first account can administer GOFR. Start with a lowercase letter, then use lowercase letters, numbers or underscores (31 characters max). Use 12–128 printable password characters without a colon.");
    let identity = adw::PreferencesGroup::new();
    let name = adw::EntryRow::builder().title("Username").build();
    let password = adw::PasswordEntryRow::builder().title("Password").build();
    let repeat = adw::PasswordEntryRow::builder().title("Repeat password").build();
    identity.add(&name);
    identity.add(&password);
    identity.add(&repeat);
    account.append(&identity);
    account.append(&label("Review checks your destination, account name and the installation image. Your password stays in this window until you confirm."));
    if preview {
        account.append(&label("Use made-up test details, not a real password."));
    }

    let review = pane(&stack, Page::Review, "Ready to install?",
        "This creates a new partition table and filesystems on the whole drive shown below and adds a VM firmware entry. Once writing begins, you cannot undo it here.");
    let summary = label("");
    summary.add_css_class("heading");
    review.append(&summary);
    let confirm = adw::EntryRow::builder().title("Type the drive serial to confirm").build();
    let changed = sender.input_sender().clone();
    confirm.connect_changed(move |_| { let _ = changed.send(Msg::Edited); });
    let verification = adw::PreferencesGroup::new();
    verification.add(&confirm);
    review.append(&verification);
    review.append(&label("The review expires in 20 minutes. Go back to change a choice and review it again."));

    let installing = pane(&stack, Page::Installing, "Installing GOFR",
        "Keep the VM powered on and the live media attached until the installer finishes.");
    let spinner = gtk::Spinner::new();
    spinner.set_size_request(48, 48);
    spinner.set_halign(gtk::Align::Center);
    installing.append(&spinner);
    let meter = gtk::ProgressBar::new();
    meter.set_show_text(true);
    installing.append(&meter);

    let finish = gtk::Box::new(gtk::Orientation::Vertical, 18);
    let result_icon = gtk::Image::new();
    result_icon.set_pixel_size(68);
    let result = label("");
    result.add_css_class("title-2");
    finish.append(&result_icon);
    finish.append(&result);
    let guidance = label("");
    guidance.set_selectable(true);
    finish.append(&guidance);
    stack.add_named(&finish, Some(Page::End.id()));
    (Ui { root: root.clone(), stack, scroll, drive, summary, notice, step,
          scan, next, back, spinner, meter, guidance, result, result_icon },
     Fields { locale, layout, zone, name, password, repeat, confirm })
}

impl Wizard {
    fn scan(&mut self, sender: &ComponentSender<Self>) {
        if self.scanning { return; }
        self.scanning = true;
        self.review = None;
        self.drive = None;
        self.fraction = None;
        self.retry = false;
        self.fields.confirm.set_text("");
        self.message = "";
        let preview = self.preview;
        let out = sender.input_sender().clone();
        thread::spawn(move || { let _ = out.send(Msg::Scanned(client::probe(preview))); });
    }

    fn prepare_review(&mut self, sender: &ComponentSender<Self>) {
        let Some(drive) = &self.drive else { return };
        let name = self.fields.name.text();
        let selection = self.fields.selection(drive, name.as_str());
        let Ok(bytes) = serde_json::to_vec(&selection) else {
            self.message = "Unable to prepare a review.";
            return;
        };
        self.review = None;
        self.reviewing = true;
        self.message = "Checking the installation image, account and partition plan. No disk changes yet.";
        self.fields.confirm.set_text("");
        let preview = self.preview;
        let out = sender.input_sender().clone();
        thread::spawn(move || {
            let _ = out.send(Msg::Reviewed(client::review(preview, bytes)));
        });
    }

    fn start(&mut self, sender: &ComponentSender<Self>) {
        let (Some(drive), Some(review)) = (&self.drive, &self.review) else { return };
        if self.fields.confirm.text().as_str() != drive.serial.as_str() {
            self.message = "Enter the exact serial displayed above.";
            return;
        }
        if self.preview {
            self.fields.clear_password();
            self.page = Page::End;
            self.success = true;
            self.message = "Preview complete. No installer service, disk or firmware was accessed.";
            return;
        }
        let name = self.fields.name.text();
        let secret = self.fields.password.text();
        let req = Request { selection: self.fields.selection(drive, name.as_str()),
                            secret: secret.as_str(), ticket: &review.ticket, consent: true };
        let Ok(bytes) = serde_json::to_vec(&req) else {
            self.message = "Unable to prepare this request.";
            return;
        };
        self.fields.clear_password();
        self.page = Page::Installing;
        self.locked.set(true);
        self.review = None;
        self.fraction = None;
        self.message = "Waiting for the installation service";
        let out = sender.input_sender().clone();
        thread::spawn(move || {
            let result = client::deploy(Payload(bytes), |status| {
                let _ = out.send(Msg::Progress(status));
            });
            let _ = out.send(Msg::Complete(result));
        });
    }
}

impl SimpleComponent for Wizard {
    type Init = bool;
    type Input = Msg;
    type Output = ();
    type Root = adw::ApplicationWindow;
    type Widgets = Ui;

    fn init_root() -> Self::Root {
        adw::ApplicationWindow::builder().title("Install GOFR").default_width(760)
            .default_height(640).build()
    }

    fn init(preview: bool, root: Self::Root, sender: ComponentSender<Self>) -> ComponentParts<Self> {
        let style = adw::StyleManager::default();
        if !style.is_high_contrast() { root.add_css_class("yaru-gofr"); }
        let weak = root.downgrade();
        style.connect_high_contrast_notify(move |s| {
            if let Some(window) = weak.upgrade() {
                if s.is_high_contrast() { window.remove_css_class("yaru-gofr"); }
                else { window.add_css_class("yaru-gofr"); }
            }
        });
        relm4::set_global_css(include_str!("yaru.css"));
        let locked = Rc::new(Cell::new(false));
        let (mut widgets, fields) = setup(&root, &sender, preview, locked.clone());
        let model = Self { preview, page: Page::Hello, fields, drive: None,
                           scanning: false, reviewing: false, review: None, fraction: None,
                           retry: false, message: "", success: false, locked };
        model.update_view(&mut widgets, sender);
        ComponentParts { model, widgets }
    }

    fn update(&mut self, msg: Msg, sender: ComponentSender<Self>) {
        use Page::*;
        match msg {
            Msg::Scan if self.page == Storage => self.scan(&sender),
            Msg::Scanned(result) if self.page == Storage && self.scanning => {
                self.scanning = false;
                match result {
                    Ok(d) => self.drive = Some(d),
                    Err(e) => self.message = e,
                }
            }
            Msg::Reviewed(result) if self.page == Account && self.reviewing => {
                self.reviewing = false;
                match result {
                    Ok(data) => {
                        self.review = Some(data);
                        self.page = Review;
                        self.message = "";
                    }
                    Err(error) => self.message = error,
                }
            }
            Msg::Back if !self.scanning && !self.reviewing && self.page != Installing => {
                self.review = None;
                self.message = "";
                self.fields.confirm.set_text("");
                self.page = match self.page {
                    Hello | End => { relm4::main_application().quit(); return; }
                    Region => Hello, Storage => Region, Account => {
                        self.fields.clear_password();
                        self.scan(&sender);
                        Storage
                    }
                    Review => Account, Installing => return,
                };
            }
            Msg::Next if !self.scanning && !self.reviewing && self.page != Installing => {
                self.message = "";
                match self.page {
                    Hello => self.page = Region,
                    Region => { self.page = Storage; self.scan(&sender); }
                    Storage if self.drive.is_some() => self.page = Account,
                    Account => {
                        if !client::account_valid(&self.fields.name.text(),
                            &self.fields.password.text(), &self.fields.repeat.text()) {
                            self.message = "Check your username, password length and matching passwords.";
                            return;
                        }
                        self.prepare_review(&sender);
                    }
                    Review => self.start(&sender),
                    End if self.retry => {
                        self.page = Storage;
                        self.scan(&sender);
                    }
                    End => relm4::main_application().quit(),
                    _ => {}
                }
            }
            Msg::Progress(info) if self.page == Installing => {
                self.message = info.label;
                self.fraction = info.fraction;
            }
            Msg::Complete(outcome) if self.page == Installing => {
                self.success = outcome.is_ok();
                self.retry = matches!(&outcome, Err(e) if !e.may_have_written);
                self.fraction = None;
                self.page = End;
                self.locked.set(false);
                self.message = match outcome {
                    Ok(()) => "Shut down the VM and eject the live ISO. Start the VM to sign in and choose your future boot route.",
                    Err(e) => e.message,
                };
            }
            _ => {}
        }
    }

    fn update_view(&self, w: &mut Ui, _sender: ComponentSender<Self>) {
        use Page::*;
        let p = self.page;
        let title = match p {
            Hello => "GOFR 45  ·  Strata", Region => "1 of 4  ·  Region",
            Storage => "2 of 4  ·  Drive", Account => "3 of 4  ·  Account",
            Review => "4 of 4  ·  Review", Installing => "Installing", End => "GOFR",
        };
        w.step.set_text(&format!("{}{}", if self.preview { "Preview  ·  " } else { "" }, title));
        w.next.set_label(match p {
            Hello => "Set up GOFR", Review if self.preview => "Finish preview",
            Review => "Install on this drive", Account if self.reviewing => "Checking…",
            Account => "Review installation", End if self.retry => "Check drive again",
            End => "Close", _ => "Continue",
        });
        if p == Review && !self.preview {
            w.next.remove_css_class("suggested-action");
            w.next.add_css_class("destructive-action");
        } else {
            w.next.remove_css_class("destructive-action");
            w.next.add_css_class("suggested-action");
        }
        w.back.set_label(if p == Hello { "Try Strata" } else { "Back" });
        w.back.set_visible(!matches!(p, Installing | End));
        w.back.set_sensitive(!self.scanning && !self.reviewing);
        w.stack.set_sensitive(!self.reviewing);
        let confirmed = self.drive.as_ref().is_some_and(|d|
            self.fields.confirm.text().as_str() == d.serial.as_str());
        w.next.set_sensitive(!self.scanning && !self.reviewing
            && (p != Storage || self.drive.is_some())
            && (p != Review || (self.review.is_some() && confirmed)));
        w.next.set_visible(p != Installing);
        w.root.set_deletable(p != Installing);
        w.scan.set_sensitive(!self.scanning);
        w.spinner.set_visible(p == Installing && self.fraction.is_none());
        w.spinner.set_spinning(p == Installing && self.fraction.is_none());
        w.meter.set_visible(p == Installing && self.fraction.is_some());
        if let Some(fraction) = self.fraction { w.meter.set_fraction(fraction); }
        w.notice.set_text(self.message);
        w.notice.set_visible(!self.message.is_empty());
        if let Some(disk) = &self.drive {
            w.drive.set_text(&disk.description());
            if p == Review {
                let (locale, layout, zone) = self.fields.region();
                if let Some(r) = &self.review {
                    let state = if self.preview { "Sample plan" } else { "Image and partition plan checked" };
                    w.summary.set_text(&format!(
                        "{state}\n{}\n\n4 GiB EFI · remaining space Btrfs, / and /home\n\
                         Unencrypted · writable Fedora 45 · DNF\n\
                         {:.1} GiB before compression · Strata Shell\n\
                         systemd-boot · RustyUKI · {}\n\n\
                         Administrator: {}\n{} · {} · {}",
                        disk.description(), r.unpacked as f64 / 1073741824.0, r.kernel,
                        self.fields.name.text(), locale, layout, zone));
                }
            }
        } else {
            w.drive.set_text(if self.scanning { "Checking drives…" } else { "No eligible destination" });
        }
        if p == End {
            w.result.set_text(if self.retry { "Installation stopped before writing" }
                else if !self.success { "Installation stopped. The disk may be partly written." }
                else if self.preview { "Preview finished" } else { "GOFR is installed" });
            let guidance = if self.success { "" }
                else if self.retry { "Review the destination again. You’ll need to re-enter your password." }
                else { "Keep this session open. Do not boot the target or retry on the same virtual disk.\n\
                        Check /run/gofr-deploy/last-install.json if available, then use a fresh VM disk and firmware variables." };
            w.guidance.set_text(guidance);
            w.guidance.set_visible(!guidance.is_empty());
            w.result_icon.set_icon_name(Some(if self.success { "emblem-ok-symbolic" } else { "dialog-warning-symbolic" }));
        }
        if w.stack.visible_child_name().as_deref() != Some(p.id()) {
            w.stack.set_visible_child_name(p.id());
            w.scroll.vadjustment().set_value(0.0);
            match p {
                Review => { self.fields.confirm.grab_focus(); }
                Account => { self.fields.name.grab_focus(); }
                Region => { self.fields.locale.grab_focus(); }
                _ => { w.next.grab_focus(); }
            }
        }
    }
}

fn main() {
    let preview = std::env::args().any(|a| a == "--preview")
        || !Path::new("/usr/lib/gofr/live-system").is_file();
    let app = RelmApp::new(if preview { "io.github.glitchslayed.GofrInstaller.Preview" }
        else { "io.github.glitchslayed.GofrInstaller" });
    app.with_args(vec!["gofr-installer".into()]).run::<Wizard>(preview);
}
