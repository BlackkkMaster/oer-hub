(() => {
    const tools = document.getElementById("tree-tools");
    if (!tools) return;

    const tree = document.getElementById("discipline-tree");
    const query = document.getElementById("tree-query");
    const status = document.getElementById("tree-status");
    const toggle = document.getElementById("tree-toggle");
    const sections = [...tree.querySelectorAll("details")];
    const normalize = value => value.toLowerCase().replaceAll("ё", "е").trim().replace(/\s+/g, " ");
    const items = [...tree.querySelectorAll(".tree-item")].map(row => {
        const folder = row.closest(".tree-folder")?.querySelector("summary span");
        const title = row.querySelector("a");
        const author = row.querySelector(".text-muted span");
        return { row, text: normalize([folder, title, author].map(el => el?.textContent).join(" ")) };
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
        if (term && !previous) previous = new Set(sections.filter(section => section.open));
        let found = 0;
        for (const { row, text } of items) {
            row.hidden = !text.includes(term);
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
            : "Совпадений нет. Измените запрос или очистите поле.";
        toggle.hidden = !found;
        updateToggle();
    }
    query.addEventListener("input", filter);
    window.addEventListener("pageshow", filter);
    tools.hidden = false;
    filter();
})();
