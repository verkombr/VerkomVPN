//! Windows: icone e informacoes de versao embutidos no .exe (o Explorer
//! mostra o icone; o SignPath confere o ProductName "VerkomVPN" antes de
//! assinar — packaging/windows/signpath/app.xml). Nos outros sistemas nao
//! faz nada.

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=../../assets/icons/verkomvpn.ico");
    #[cfg(windows)]
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        let mut res = winresource::WindowsResource::new();
        res.set_icon("../../assets/icons/verkomvpn.ico")
            .set("ProductName", "VerkomVPN")
            .set("FileDescription", "VerkomVPN - servico")
            .set("CompanyName", "Verkom")
            .set("LegalCopyright", "Apache-2.0");
        res.compile().expect("recursos do Windows (icone/versao)");
    }
}
