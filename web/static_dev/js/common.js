(() => {
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

    /** Создаёт элемент; текст только через textContent, чтобы чужой HTML не исполнялся. */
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

    const INLINE = /\[([^\]\n]+)\]\((https?:\/\/(?:[^\s()]|\([^\s()]*\))+)\)|\*\*([^\n]+?)\*\*|`([^`\n]+)`|\*([^*\s][^*\n]*)\*/g;

    /** Добавляет в узел строку с Markdown-разметкой: ссылки, жирный, курсив, код. */
    function inline(node, text) {
        let last = 0;
        for (const m of text.matchAll(INLINE)) {
            node.append(text.slice(last, m.index));
            last = m.index + m[0].length;
            if (m[4] !== undefined) {
                node.append(el('code', '', m[4]));
                continue;
            }
            const child = el(m[2] ? 'a' : m[3] ? 'strong' : 'em');
            if (m[2]) {
                child.href = m[2];
                child.target = '_blank';
                child.rel = 'noopener noreferrer';
            }
            inline(child, m[1] || m[3] || m[5]);
            node.append(child);
        }
        node.append(text.slice(last));
    }

    /** Превращает Markdown в DOM-узлы без innerHTML (заголовки, списки, абзацы). */
    function markdown(node, text) {
        let block = null;
        text.split(/\r?\n/).forEach((line) => {
            const head = line.match(/^#{1,6}\s+(.*)/);
            const item = line.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)/);
            if (!line.trim()) {
                block = null;
            } else if (head) {
                inline(node.appendChild(el('h4')), head[1]);
                block = null;
            } else if (item) {
                const tag = item[1] ? 'OL' : 'UL';
                if (!block || block.tagName !== tag) {
                    block = node.appendChild(el(tag));
                    if (item[1]) block.start = Number(item[1]);
                }
                inline(block.appendChild(el('li')), item[2]);
            } else {
                if (!block || block.tagName !== 'P') block = node.appendChild(el('p'));
                else block.append(el('br'));
                inline(block, line);
            }
        });
    }

    /** Своё окно подтверждения: result — Promise<boolean>, close() закрывает без решения. */
    function confirmBox({ title, content, accept = 'Подтвердить', reject = 'Отмена', danger = false }) {
        const dialog = el('dialog', `dialog confirm${danger ? ' confirm--danger' : ''}`);
        dialog.setAttribute('role', 'alertdialog');
        dialog.setAttribute('aria-label', title);
        const body = el('div', 'confirm__body');
        body.append(content);
        const actions = el('div', 'dialog__actions');
        const no = el('button', 'btn btn--ghost', reject);
        const yes = el('button', `btn${danger ? ' btn--danger' : ''}`, accept);
        no.type = yes.type = 'button';
        no.autofocus = true;
        actions.append(no, yes);
        dialog.append(el('h2', '', title), body, actions);
        document.body.append(dialog);

        // Esc не закрывает окно: нужно явно принять или отклонить
        dialog.addEventListener('cancel', (event) => event.preventDefault());
        dialog.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') event.preventDefault();
        });
        const close = () => {
            dialog.close();
            dialog.remove();
        };
        const result = new Promise((resolve) => {
            const done = (value) => {
                close();
                resolve(value);
            };
            no.addEventListener('click', () => done(false));
            yes.addEventListener('click', () => done(true));
        });
        dialog.showModal();
        return { result, close };
    }

    window.AiChef = { el, postJson, markdown, confirmBox };

    document.querySelectorAll('form[data-confirm]').forEach((form) => {
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const box = confirmBox({
                title: 'Удалить чат?', content: form.dataset.confirm, accept: 'Удалить', danger: true,
            });
            if (await box.result) form.submit();
        });
    });
})();
