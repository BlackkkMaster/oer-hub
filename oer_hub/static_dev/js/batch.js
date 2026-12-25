(() => {
    const form = document.getElementById("batch-form");
    const picker = document.getElementById("batch-files");
    const drop = document.getElementById("batch-drop");
    const list = document.getElementById("batch-preview");
    const progress = document.getElementById("batch-progress");
    const submit = form.querySelector("[type=submit]");
    const fields = form.querySelector("fieldset");
    const pending = new Map();
    picker.required = false;

    function update() {
        submit.disabled = !pending.size;
        progress.textContent = pending.size ? `Ожидают загрузки — ${pending.size}. Проверьте названия.` : "";
    }

    function add(files) {
        if (fields.disabled) return;
        for (const file of files) {
            const row = document.getElementById("batch-row").content.firstElementChild.cloneNode(true);
            const title = row.querySelector("input");
            const remove = row.querySelector("button");
            const result = row.lastElementChild;
            row.querySelector("span").textContent = `${file.name} · ${Math.ceil(file.size / 1024)} КБ`;
            title.value = file.name.replace(/\.[^.]+$/, "").replaceAll("_", " ").trim() || file.name;
            title.setAttribute("aria-label", `Название для ${file.name}`);
            remove.setAttribute("aria-label", `Убрать ${file.name}`);
            remove.onclick = () => {
                pending.delete(row);
                row.remove();
                update();
                picker.focus();
            };
            if (!file.size || file.size > Number(picker.dataset.limit)) {
                result.textContent = file.size ? "Превышен лимит 50 МБ. Файл пропущен." : "Пустой файл пропущен.";
                result.classList.add("text-danger");
                title.disabled = true;
            } else {
                pending.set(row, {file, title, result, remove});
            }
            list.append(row);
        }
        picker.value = "";
        update();
    }

    picker.onchange = () => add(picker.files);
    drop.ondragover = event => {
        event.preventDefault();
        drop.classList.add("bg-primary-subtle");
    };
    drop.ondragleave = () => drop.classList.remove("bg-primary-subtle");
    drop.ondrop = event => {
        event.preventDefault();
        drop.ondragleave();
        add(event.dataTransfer.files);
    };

    form.onsubmit = async event => {
        event.preventDefault();
        if (fields.disabled || !pending.size) return;
        const shared = new FormData(form);
        fields.disabled = submit.disabled = true;
        const total = pending.size;
        let done = 0;
        for (const [row, {file, title, result, remove}] of pending) {
            progress.textContent = `Загрузка ${++done} из ${total} — ${file.name}`;
            shared.set("files", file);
            shared.set("titles", title.value);
            result.className = "small mt-1 text-danger";
            try {
                const response = await fetch(form.action, {
                    method: "POST", body: shared, headers: {Accept: "application/json"}
                });
                const data = await response.json();
                if (data.errors.length) {
                    result.textContent = data.errors.join(" ");
                    continue;
                }
                const saved = data.results[0];
                const link = document.createElement("a");
                link.href = saved.url;
                link.textContent = "Открыть материал";
                result.className = "small mt-1 " + (saved.warning ? "text-warning-emphasis" : "text-success");
                result.replaceChildren(saved.warning || "Добавлен.", " ", link);
                pending.delete(row);
                title.disabled = true;
                remove.hidden = true;
            } catch {
                result.textContent = "Ответ не получен. Перед повтором проверьте, появился ли материал в дисциплине.";
                break;
            }
        }
        fields.disabled = false;
        update();
        progress.textContent = `Добавлено ${total - pending.size} из ${total}.` +
            (pending.size ? " Проверьте оставшиеся файлы перед повтором." : "");
    };
    update();
})();
