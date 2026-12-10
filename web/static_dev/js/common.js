(() => {
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

    // Все тексты вставляются через textContent: чужой HTML не исполняется
    /** Создаёт элемент с классом и текстом (через textContent). */
    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined && text !== null) node.textContent = text;
        return node;
    }

    /** POST-запрос с JSON и CSRF; бросает ошибку, если сервер отказал. */
    async function postJson(url, body) {
        const response = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
            body: JSON.stringify(body || {}),
        });
        let data = {};
        try {
            data = await response.json();
        } catch (err) {
            data = {};
        }
        if (!response.ok) {
            throw new Error(data.error || 'Ошибка сервера');
        }
        return data;
    }

    window.AiChef = { el, postJson };

    // Подтверждение удаления чата
    document.querySelectorAll('form[data-confirm]').forEach((form) => {
        form.addEventListener('submit', (event) => {
            if (!window.confirm(form.dataset.confirm)) {
                event.preventDefault();
            }
        });
    });
})();
