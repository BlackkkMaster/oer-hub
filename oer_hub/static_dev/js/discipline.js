(() => {
    const tools = document.getElementById("tree-tools");
    if (!tools) return;

    const tree = document.getElementById("discipline-tree");
    const query = document.getElementById("tree-query");
    const status = document.getElementById("tree-status");
    const feedback = document.getElementById("tree-feedback");
    query.placeholder = "Название, папка или автор";
    query.setAttribute("aria-label", query.placeholder);
    const toggle = document.getElementById("tree-toggle");
    const sections = [...tree.querySelectorAll("details")];
    const key = "oer.tree." + tree.dataset.discipline;
    try {
        const saved = JSON.parse(sessionStorage.getItem(key));
        for (const section of sections) {
            if (typeof saved?.[section.dataset.key] === "boolean") {
                section.open = saved[section.dataset.key];
            }
        }
    } catch { /* Storage is optional. */ }
    window.addEventListener("pagehide", () => {
        const state = sections.map(section => [
            section.dataset.key, previous ? previous.has(section) : section.open
        ]);
        try { sessionStorage.setItem(key, JSON.stringify(Object.fromEntries(state))); }
        catch { /* Storage is optional. */ }
    });
    const normalize = value => value.toLowerCase().replaceAll("ё", "е").trim().replace(/\s+/g, " ");
    const items = [...tree.querySelectorAll(".tree-item")].map(row => {
        const folder = row.closest(".tree-folder")?.querySelector("summary span");
        const title = row.querySelector("a");
        const author = row.querySelector(".text-muted span");
        const text = normalize([folder, title, author].map(el => el?.textContent).join(" "));
        return { row, text, numbers: text.match(/\d+/g) || [] };
    });

    const expanded = () => sections.every(section => section.hidden || section.open);
    function updateToggle() {
        toggle.textContent = expanded() ? "Свернуть всё" : "Развернуть всё";
    }
    toggle.addEventListener("click", () => {
        const open = !expanded();
        for (const section of sections) {
            if (!section.hidden) section.open = open;
        }
    });
    tree.addEventListener("toggle", updateToggle, true);

    // Clearing the filter should restore the reader's previous place in the tree.
    let previous;
    function filter() {
        const term = normalize(query.value);
        const words = term.split(" ");
        if (term && !previous) previous = new Set(sections.filter(section => section.open));
        let found = 0;
        for (const { row, text, numbers } of items) {
            row.hidden = !words.every(word => /^\d+$/.test(word)
                ? numbers.includes(word) : text.includes(word));
            if (!row.hidden) found++;
        }
        for (const section of sections) {
            const count = section.querySelectorAll(".tree-item:not([hidden])").length;
            section.hidden = !count;
            section.querySelector("summary .badge").textContent = count;
            if (previous) section.open = term ? !!count : previous.has(section);
        }
        if (!term) previous = null;
        status.textContent = !term ? "" : found
            ? `Найдено ${found} из ${items.length}`
            : "В списке совпадений нет";
        feedback.hidden = !term;
        toggle.hidden = !found;
        updateToggle();
    }
    query.addEventListener("input", filter);
    function revealMaterial() {
        const row = document.getElementById(location.hash.slice(1));
        if (!row?.matches(".tree-item") || !tree.contains(row)) return;
        if (row.hidden) {
            query.value = "";
            filter();
        }
        for (const section of sections) {
            if (section.contains(row)) section.open = true;
        }
        row.querySelector("a").focus({preventScroll: true});
        row.scrollIntoView({block: "center"});
    }
    window.addEventListener("pageshow", () => {
        filter();
        revealMaterial();
    });
    window.addEventListener("hashchange", revealMaterial);
    tools.addEventListener("submit", event => {
        if (!query.value.trim()) event.preventDefault();
    });
    filter();
})();
