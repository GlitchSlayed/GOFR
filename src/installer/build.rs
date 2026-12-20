// SPDX-License-Identifier: MIT
//! Compile the same region table the live helper validates. No separate UI allow-list.
use std::{env, fs, path::PathBuf};

fn main() {
    let source = "../../profiles/strata.json";
    println!("cargo:rerun-if-changed={source}");
    let profile: serde_json::Value =
        serde_json::from_slice(&fs::read(source).expect("GOFR profile")).expect("profile JSON");
    let mut output = String::new();
    for key in ["locales", "layouts", "zones"] {
        let options = profile["region"][key].as_array().expect("region choices");
        let strings: Vec<&str> = options.iter().map(|v| v.as_str().expect("region name")).collect();
        assert!(!strings.is_empty());
        output.push_str(&format!("pub const {}: &[&str] = &{:?};\n", key.to_uppercase(), strings));
    }
    fs::write(PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("choices.rs"), output)
        .expect("write region choices");
}
