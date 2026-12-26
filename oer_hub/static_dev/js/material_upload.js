(() => {
    const form = document.getElementById("material-form");
    const zone = document.getElementById("drop-zone");
    const input = form.elements.file;
    const title = form.elements.namedItem("title");
    const status = document.getElementById("chosen-file");
    const clear = document.getElementById("clear-file");
    const folders = document.getElementById("folder-shortcuts");
    const batch = document.getElementById("batch-upload-link");
    if (batch) {
        const syncDestination = () => {
            const url = new URL(batch.href);
            url.searchParams.set("semester", form.elements.semester.value || "common");
            url.searchParams.set("folder", form.elements.folder.value);
            batch.href = url.href;
        };
        form.elements.semester.addEventListener("input", syncDestination);
        form.elements.folder.addEventListener("input", syncDestination);
        batch.addEventListener("click", syncDestination);
        window.addEventListener("pageshow", syncDestination);
    }
    if (folders) {
        folders.hidden = false;
        folders.querySelectorAll("button").forEach(button => {
            button.addEventListener("click", () => {
                form.elements.folder.value = button.dataset.folder;
                form.elements.folder.dispatchEvent(new Event("input"));
                form.elements.folder.focus();
            });
        });
    }
    form.addEventListener("invalid", event => {
        const panel = event.target.closest("details");
        if (panel) panel.open = true;
    }, true);

    let suggested = "";
    const update = (message = "") => {
        const file = input.files[0];
        if (file && input.accept && !file.name.toLowerCase().endsWith(input.accept.toLowerCase())) {
            message = "Для новой версии выберите файл " + input.accept + ". Другой формат можно добавить как отдельный материал.";
        }
        if (file && !file.size) message = "Файл пуст. Выберите другой файл.";
        if (file && file.size > Number(input.dataset.maxBytes)) {
            message = "Размер файла превышает 50 МБ. Выберите другой файл.";
        }
        input.setCustomValidity(message);
        document.getElementById("id_file_error")?.remove();
        input.setAttribute("aria-invalid", String(Boolean(message)));
        clear.hidden = !file;
        status.classList.toggle("text-danger", Boolean(message));
        status.textContent = message;
        if (!message && file) {
            const size = file.size < 1048576
                ? Math.ceil(file.size / 1024) + " КБ"
                : (file.size / 1048576).toLocaleString("ru", {maximumFractionDigits: 2}) + " МБ";
            status.textContent = file.name + " · " + size;
            if (title && (!title.value.trim() || title.value === suggested)) {
                suggested = file.name.replace(/(.+)\.[^.]+$/, "$1").replaceAll("_", " ").trim();
                title.value = suggested;
                title.dispatchEvent(new Event("input", {bubbles: true}));
            }
        }
    };
    input.addEventListener("change", () => update());
    clear.addEventListener("click", () => {
        input.value = "";
        update();
        input.focus();
    });
    const highlight = active => {
        zone.classList.toggle("border-primary", active);
        zone.classList.toggle("bg-primary-subtle", active);
        zone.classList.toggle("bg-light", !active);
        zone.classList.toggle("border-primary-subtle", !active);
    };
    zone.addEventListener("dragover", event => {
        event.preventDefault();
        highlight(true);
    });
    zone.addEventListener("dragleave", event => {
        if (!zone.contains(event.relatedTarget)) highlight(false);
    });
    zone.addEventListener("drop", event => {
        event.preventDefault();
        highlight(false);
        const files = event.dataTransfer.files;
        if (files.length !== 1) {
            input.value = "";
            update("Выберите один файл для загрузки.");
            return;
        }
        input.files = files;
        update();
    });

    const submit = form.querySelector('button[type="submit"]');
    const label = submit.textContent;
    form.addEventListener("submit", () => {
        submit.disabled = true;
        submit.textContent = "Сохранение…";
    });
    window.addEventListener("pageshow", () => {
        submit.disabled = false;
        submit.textContent = label;
        if (input.files.length) update();
    });
})();
