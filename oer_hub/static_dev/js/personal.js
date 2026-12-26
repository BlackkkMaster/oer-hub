(() => {
    const bookmark = document.getElementById("bookmark");
    const panel = document.getElementById("personal");
    const actions = document.querySelectorAll("[data-recent-id]");
    if (!bookmark && !panel && !actions.length) return;

    const prefix = "oer.reader." + document.body.dataset.reader + ".";
    const status = document.getElementById("bookmark-status") || panel?.querySelector("[role=status]");
    function read(name) {
        try {
            const ids = JSON.parse(localStorage.getItem(prefix + name));
            return Array.isArray(ids) ? ids.filter(id => typeof id === "string" && /^\d{1,18}$/.test(id)) : [];
        } catch { return []; }
    }
    function write(name, ids) {
        try {
            localStorage.setItem(prefix + name, JSON.stringify(ids));
            return true;
        } catch {
            if (status) status.textContent = "Не удалось сохранить данные в этом браузере.";
            return false;
        }
    }
    function remembering() {
        try { return localStorage.getItem(prefix + "paused") !== "true"; }
        catch { return false; }
    }

    function rememberMaterial(id) {
        if (remembering()) write("recent", [...new Set([id, ...read("recent")])].slice(0, 10));
    }
    for (const action of actions) {
        action.addEventListener("click", () => rememberMaterial(action.dataset.recentId));
    }
    if (!bookmark && !panel) return;

    if (bookmark) {
        const id = bookmark.dataset.id;
        const sync = () => {
            const active = read("favorites").includes(id);
            bookmark.setAttribute("aria-pressed", String(active));
            bookmark.querySelector("span").textContent = active ? "В избранном" : "В избранное";
            bookmark.title = active ? "Убрать из избранного" : "Сохранить в этом браузере";
        };
        bookmark.onclick = () => {
            let ids = read("favorites");
            if (ids.includes(id)) ids = ids.filter(value => value !== id);
            else if (ids.length >= 100) {
                status.textContent = "В избранном уже 100 материалов. Удалите один, чтобы добавить новый.";
                return;
            } else ids.unshift(id);
            status.textContent = "";
            if (write("favorites", ids)) sync();
        };
        bookmark.hidden = false;
        window.addEventListener("pageshow", () => {
            sync();
            rememberMaterial(id);
        });
        window.addEventListener("storage", sync);
        return;
    }

    const remember = panel.querySelector("#remember-history");
    const history = panel.querySelector("#recent");
    const favorites = panel.querySelector("#favorites");

    function populate(section, items, ids) {
        const list = section.querySelector("div");
        list.replaceChildren();
        const valid = ids.filter(id => items[id]);
        section.hidden = !valid.length;
        section.querySelector(".badge").textContent = valid.length;
        for (const id of valid) {
            const item = items[id];
            const row = document.createElement("div");
            row.className = "border-top py-2";
            const link = document.createElement("a");
            link.href = item.url;
            link.textContent = item.title;
            const subject = document.createElement("small");
            subject.className = "text-muted d-block";
            subject.textContent = item.discipline + (item.semester ? ` · Семестр ${item.semester}` : "");
            row.append(link, subject);
            list.append(row);
        }
        if (valid.length !== ids.length) write(section.id, valid);
    }

    let current;
    async function render() {
        current?.abort();
        current = new AbortController();
        const marked = read("favorites");
        remember.checked = remembering();
        const recent = remember.checked ? read("recent") : [];
        const ids = new Set([...marked, ...recent]);
        favorites.hidden = history.hidden = true;
        panel.hidden = !ids.size && remember.checked;
        status.textContent = "";
        if (!ids.size) return;
        const body = new FormData();
        body.set("csrfmiddlewaretoken", panel.querySelector("input[name=csrfmiddlewaretoken]").value);
        for (const id of ids) body.append("ids", id);
        try {
            const response = await fetch(panel.dataset.url, {method: "POST", body, signal: current.signal});
            if (!response.ok) throw new Error();
            const items = await response.json();
            populate(favorites, items, marked);
            populate(history, items, recent);
        } catch (error) {
            if (error.name !== "AbortError") status.textContent = "Список материалов временно недоступен.";
        }
    }
    function clear() {
        if (write("recent", [])) render();
    }
    history.querySelector("button").onclick = clear;
    remember.onchange = () => {
        if (write("paused", !remember.checked)) clear();
    };
    window.addEventListener("pageshow", render);
    window.addEventListener("storage", event => {
        if (event.key?.startsWith(prefix)) render();
    });
})();
