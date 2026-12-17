document.querySelectorAll("[data-copy-link]").forEach((button) => {
    button.addEventListener("click", async () => {
        const input = document.getElementById(button.dataset.copyLink);
        const status = document.getElementById(`${button.dataset.copyLink}-status`);
        if (!input || !status) return;

        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(input.value);
            } else {
                input.focus();
                input.select();
                if (!document.execCommand("copy")) throw new Error("copy failed");
            }
            status.textContent = "Ссылка скопирована";
            status.className = "small mt-1 text-success";
        } catch {
            input.focus();
            input.select();
            status.textContent = "Не удалось скопировать автоматически. Ссылка выделена — скопируйте её вручную.";
            status.className = "small mt-1 text-danger";
        }
    });
});

document.querySelectorAll("[data-copy-url]").forEach((button) => {
    button.addEventListener("click", async () => {
        const status = document.getElementById(button.dataset.copyStatus);
        const url = new URL(button.dataset.copyUrl, window.location.href).href;
        try {
            if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
            await navigator.clipboard.writeText(url);
            if (status) {
                status.className = "small text-success";
                status.textContent = "Ссылка на версию скопирована";
            }
        } catch {
            window.prompt("Скопируйте ссылку на версию:", url);
            if (status) {
                status.className = "small text-muted";
                status.textContent = "Ссылка показана для ручного копирования";
            }
        }
    });
});
