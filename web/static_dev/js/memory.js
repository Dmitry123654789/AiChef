(() => {
    const { el, postJson, confirmBox } = window.AiChef;
    const list = document.getElementById('memory-list');
    const form = document.getElementById('memory-form');
    const keyInput = document.getElementById('memory-key');
    const valueInput = document.getElementById('memory-value');
    let items = JSON.parse(document.getElementById('memory-data').textContent);

    /** Перерисовывает список записей памяти. */
    function render() {
        list.innerHTML = '';
        if (!items.length) {
            list.appendChild(el('li', 'hint', 'Пока ничего не сохранено.'));
            return;
        }
        items.forEach((item) => {
            const row = el('li', 'memory__row');
            row.appendChild(el('strong', '', item.key));
            row.appendChild(el('span', '', item.value));

            const edit = el('button', 'btn btn--ghost', 'Изменить');
            edit.type = 'button';
            edit.addEventListener('click', () => {
                keyInput.value = item.key;
                valueInput.value = item.value;
                valueInput.focus();
            });

            const del = el('button', 'btn btn--danger', 'Удалить');
            del.type = 'button';
            del.addEventListener('click', async () => {
                const box = confirmBox({
                    title: 'Удалить из памяти?', content: `Запись «${item.key}»: ${item.value}`,
                    accept: 'Удалить', danger: true,
                });
                if (!await box.result) return;
                try {
                    items = (await postJson(`/memory/api/${item.id}/delete/`)).items;
                    render();
                } catch (err) {
                    window.alert(err.message);
                }
            });

            row.appendChild(edit);
            row.appendChild(del);
            list.appendChild(row);
        });
    }

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        try {
            items = (await postJson('/memory/api/save/', {
                key: keyInput.value,
                value: valueInput.value,
            })).items;
            form.reset();
            render();
        } catch (err) {
            window.alert(err.message);
        }
    });

    render();
})();
