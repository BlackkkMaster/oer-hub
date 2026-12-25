(() => {
    const root = document.documentElement;
    let theme;
    try { theme = localStorage.getItem("oer.theme"); } catch { /* Optional. */ }
    root.dataset.bsTheme = theme === "dark" ? "dark" : "light";

    document.addEventListener("DOMContentLoaded", () => {
        const toggle = document.getElementById("theme-toggle");
        if (!toggle) return;
        function sync() {
            const dark = root.dataset.bsTheme === "dark";
            toggle.setAttribute("aria-pressed", String(dark));
            toggle.title = dark ? "Включить светлую тему" : "Включить тёмную тему";
        }
        toggle.onclick = () => {
            root.dataset.bsTheme = root.dataset.bsTheme === "dark" ? "light" : "dark";
            try { localStorage.setItem("oer.theme", root.dataset.bsTheme); } catch { /* Optional. */ }
            sync();
        };
        toggle.hidden = false;
        sync();
    });
})();
