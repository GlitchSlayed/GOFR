// SPDX-License-Identifier: MIT
mod client;

use client::{LAYOUTS, LOCALES, Payload, Request, Target, ZONES};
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
    Progress(&'static str),
    Complete(Result<(), &'static str>),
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
        "Your first user can administer this workstation. Use lowercase letters, numbers or underscores and a password of 12–128 characters without a colon.");
    let identity = adw::PreferencesGroup::new();
    let name = adw::EntryRow::builder().title("Username").build();
    let password = adw::PasswordEntryRow::builder().title("Password").build();
    let repeat = adw::PasswordEntryRow::builder().title("Repeat password").build();
    identity.add(&name);
    identity.add(&password);
    identity.add(&repeat);
    account.append(&identity);
    if preview {
        account.append(&label("Use made-up test details, not a real password."));
    }

    let review = pane(&stack, Page::Review, "Ready to install?",
        "This creates a new partition table and filesystems on the whole drive shown below and adds a VM firmware entry. Once writing begins, you cannot undo it here.");
    let summary = label("");
    summary.add_css_class("heading");
    review.append(&summary);
    let confirm = adw::EntryRow::builder().title("Type the drive serial to confirm").build();
    let verification = adw::PreferencesGroup::new();
    verification.add(&confirm);
    review.append(&verification);

    let installing = pane(&stack, Page::Installing, "Installing GOFR",
        "Keep the VM powered on and the live media attached until the installer finishes.");
    let spinner = gtk::Spinner::new();
    spinner.set_size_request(48, 48);
    spinner.set_halign(gtk::Align::Center);
    installing.append(&spinner);

    let finish = gtk::Box::new(gtk::Orientation::Vertical, 18);
    let result_icon = gtk::Image::new();
    result_icon.set_pixel_size(68);
    let result = label("");
    result.add_css_class("title-2");
    finish.append(&result_icon);
    finish.append(&result);
    stack.add_named(&finish, Some(Page::End.id()));
    (Ui { root: root.clone(), stack, scroll, drive, summary, notice, step,
          scan, next, back, spinner, result, result_icon },
     Fields { locale, layout, zone, name, password, repeat, confirm })
}

impl Wizard {
    fn scan(&mut self, sender: &ComponentSender<Self>) {
        if self.scanning { return; }
        self.scanning = true;
        self.drive = None;
        self.message = "";
        let preview = self.preview;
        let out = sender.input_sender().clone();
        thread::spawn(move || { let _ = out.send(Msg::Scanned(client::probe(preview))); });
    }

    fn start(&mut self, sender: &ComponentSender<Self>) {
        let Some(drive) = &self.drive else { return };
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
        let (locale, layout, zone) = self.fields.region();
        let name = self.fields.name.text();
        let secret = self.fields.password.text();
        let req = Request { token: &drive.token, serial: &drive.serial, name: name.as_str(),
                            secret: secret.as_str(), locale, layout, zone, consent: true };
        let Ok(bytes) = serde_json::to_vec(&req) else {
            self.message = "Unable to prepare this request.";
            return;
        };
        self.fields.clear_password();
        self.page = Page::Installing;
        self.locked.set(true);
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
                           scanning: false, message: "", success: false, locked };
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
            Msg::Back if !self.scanning && self.page != Installing => {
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
            Msg::Next if !self.scanning => {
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
                        self.fields.confirm.set_text("");
                        self.page = Review;
                    }
                    Review => self.start(&sender),
                    End => relm4::main_application().quit(),
                    _ => {}
                }
            }
            Msg::Progress(info) if self.page == Installing => self.message = info,
            Msg::Complete(outcome) if self.page == Installing => {
                self.success = outcome.is_ok();
                self.page = End;
                self.locked.set(false);
                self.message = match outcome {
                    Ok(()) => "Shut down the VM and eject the live ISO. Start the VM to sign in and choose your future boot route.",
                    Err(e) => e,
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
            Review => "Install on this drive", End => "Close", _ => "Continue",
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
        w.back.set_sensitive(!self.scanning);
        w.next.set_sensitive(!self.scanning && (p != Storage || self.drive.is_some()));
        w.next.set_visible(p != Installing);
        w.root.set_deletable(p != Installing);
        w.scan.set_sensitive(!self.scanning);
        w.spinner.set_spinning(p == Installing);
        w.notice.set_text(self.message);
        w.notice.set_visible(!self.message.is_empty());
        if let Some(disk) = &self.drive {
            w.drive.set_text(&disk.description());
            if p == Review {
                let (locale, layout, zone) = self.fields.region();
                w.summary.set_text(&format!("{}\n\nGOFR 45 · Strata Shell · DNF\n4 GiB EFI · Btrfs · Unencrypted\nsystemd-boot · RustyUKI\n\n{} · {} · {} · {}",
                    disk.description(), self.fields.name.text(), locale, layout, zone));
            }
        } else {
            w.drive.set_text(if self.scanning { "Checking drives…" } else { "No eligible destination" });
        }
        if p == End {
            w.result.set_text(if !self.success { "Installation stopped. The disk may be partly written." }
                else if self.preview { "Preview finished" } else { "GOFR is installed" });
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
