(() => {
    const { el, postJson } = window.AiChef;
    const data = JSON.parse(document.getElementById('page-data').textContent);
    const chatId = data.chat_id;

    const log = document.getElementById('chat-log');
    const form = document.getElementById('chat-form');
    const input = document.getElementById('chat-input');
    const wrap = document.getElementById('board-wrap');
    const board = document.getElementById('board');
    const ropes = document.getElementById('ropes');
    const cartPanel = document.getElementById('cart-panel');
    const menu = document.getElementById('context-menu');
    const menuInfo = document.getElementById('menu-info');
    const sidebar = document.querySelector('.sidebar');
    const chatPanel = document.getElementById('chat-panel');
    const toggleHistory = document.getElementById('toggle-history');
    const toggleChat = document.getElementById('toggle-chat');
    const confirmDialog = document.getElementById('confirm-dialog');
    const confirmTitle = document.getElementById('confirm-title');
    const confirmBody = document.getElementById('confirm-body');
    const confirmAccept = document.getElementById('confirm-accept');
    const confirmReject = document.getElementById('confirm-reject');
    const editDialog = document.getElementById('edit-dialog');
    const editForm = document.getElementById('edit-form');
    const editInput = document.getElementById('edit-input');

    const ALLERGEN_LABELS = data.allergen_labels;
    const PENDING_TITLES = {
        delete: 'Удалить блюда?',
        edit: 'Применить изменения?',
        memory_write: 'Запомнить для всех чатов?',
        cart_link: 'Собрать корзину во ВкусВилле?',
    };

    let items = data.state.items;
    let pending = data.state.pending;
    let currentPending = null;
    const selected = new Set();
    const opened = new Set();
    const SVG_NS = 'http://www.w3.org/2000/svg';

    /** Читает значение из localStorage. */
    function readStore(key, fallback) {
        try {
            const raw = window.localStorage.getItem(key);
            return raw ? JSON.parse(raw) : fallback;
        } catch (err) {
            return fallback;
        }
    }

    /** Записывает значение в localStorage. */
    function writeStore(key, value) {
        try {
            window.localStorage.setItem(key, JSON.stringify(value));
        } catch (err) {
            // хранилище недоступно: настройки просто не сохранятся
        }
    }

    const MIN_ZOOM = 0.3;
    const MAX_ZOOM = 2;
    const zoomKey = `aichef-zoom-${chatId}`;
    let zoom = 1;

    // порядок наложения блоков: последний сдвинутый лежит выше всех
    const zKey = `aichef-z-${chatId}`;
    const zMap = readStore(zKey, {});
    let zTop = Object.values(zMap).reduce((m, v) => Math.max(m, Number(v) || 0), 1);

    // блок с открытым «Подробнее» всегда лежит выше остальных, чтобы панель не пряталась под ними
    const OPEN_LAYER = 100000;
    /** Слой блока; блок с открытым «Подробнее» лежит выше остальных. */
    function zFor(id) {
        return (opened.has(id) ? OPEN_LAYER : 0) + (zMap[id] || 1);
    }

    /** Поднимает блоки поверх остальных и запоминает порядок. */
    function bringToFront(ids) {
        ids.forEach((id) => {
            zTop += 1;
            zMap[id] = zTop;
            const node = board.querySelector(`.item[data-id="${id}"]`);
            if (node) node.style.zIndex = String(zFor(id));
        });
        writeStore(zKey, zMap);
    }

    // ---------- чат ----------

    // TODO(C-2, P1): под ответом агента показывать источники (название, раздел,
    //   ссылка) отдельным блоком: требование ТЗ «просмотр источников ответа».
    //   Для этого в TurnResult появится поле sources (формат согласовать с B-2),
    //   сервер сохранит его вместе с Message и отдаст в page_data.messages.
    /** Добавляет сообщение в лог чата. */
    function addMessage(text, role) {
        log.appendChild(el('div', `msg msg--${role}`, text));
        log.scrollTop = log.scrollHeight;
    }

    // ---------- представление блюда ----------

    /** Текст об аллергенах блюда для панели «Подробнее». */
    function allergenText(allergens) {
        if (allergens === null) return 'нужно проверить';
        if (!allergens.length) return 'нет';
        return allergens.map((a) => ALLERGEN_LABELS[a] || a).join(', ');
    }

    /** Сумма в рублях; прочерк, если цена ещё неизвестна. */
    function money(value) {
        return value === null || value === undefined ? '—' : `${value} ₽`;
    }

    /** Маленькая метка с текстом. */
    function chip(kind, text) {
        return el('span', `chip chip--${kind}`, text);
    }

    /** Бейдж проверки состава; null, если блюдо безопасно. */
    function statusBadge(check) {
        if (check.status === 'blocked') {
            return el('div', 'badge badge--bad', `Есть аллерген: ${check.contains.join(', ')}`);
        }
        if (check.status === 'needs_check') {
            return el('div', 'badge badge--warn', `Нужно проверить состав: ${check.unknown.join(', ')}`);
        }
        return null;
    }

    /** Панель «Подробнее»: состав, шаги и источник блюда. */
    function buildDetails(dish) {
        const panel = el('div', 'details');
        panel.appendChild(el('h3', '', 'Состав'));

        const table = el('table', 'table');
        const head = el('tr');
        ['Продукт', 'Количество', 'Цена', 'Ккал', 'Аллергены'].forEach((h) => head.appendChild(el('th', '', h)));
        table.appendChild(head);
        dish.ingredients.forEach((ing) => {
            const row = el('tr');
            const name = el('td', '', ing.name);
            if (ing.replaced_from) {
                name.appendChild(el('div', 'note', `вместо: ${ing.replaced_from}`));
            }
            row.appendChild(name);
            row.appendChild(el('td', '', `${ing.qty} ${ing.unit}`));
            row.appendChild(el('td', '', money(ing.price)));
            row.appendChild(el('td', '', String(ing.kcal)));
            const al = el('td', ing.allergens === null ? 'warn' : '', allergenText(ing.allergens));
            row.appendChild(al);
            table.appendChild(row);
        });
        panel.appendChild(table);

        const perServing = dish.cost === null ? null : Math.round(dish.cost / dish.servings);
        panel.appendChild(el('p', 'note', `Итого ${money(dish.cost)}, ${money(perServing)} на порцию.`));

        if (dish.steps && dish.steps.length) {
            panel.appendChild(el('h3', '', 'Приготовление'));
            const ol = el('ol', 'steps');
            dish.steps.forEach((s) => ol.appendChild(el('li', '', s)));
            panel.appendChild(ol);
        }

        const source = el('p', 'note');
        if (dish.source_url && /^https?:\/\//.test(dish.source_url)) {
            const a = el('a', '', 'Источник рецепта');
            a.href = dish.source_url;
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
            source.appendChild(a);
        } else {
            source.textContent = `Источник: ${dish.source_note || 'не указан'}`;
        }
        panel.appendChild(source);
        return panel;
    }

    /** Собирает карточку блюда. */
    function buildDishNode(item) {
        const dish = item.data;
        const node = el('div', 'item');
        const card = el('div', 'card');

        const head = el('div', 'card__head');
        const label = el('label', 'check');
        const box = el('input');
        box.type = 'checkbox';
        box.checked = selected.has(item.id);
        box.setAttribute('aria-label', `Выбрать «${item.title}»`);
        box.addEventListener('change', () => {
            if (box.checked) selected.add(item.id); else selected.delete(item.id);
            node.classList.toggle('is-selected', box.checked);
        });
        label.appendChild(box);
        head.appendChild(label);
        const handle = el('div', 'handle', item.title);
        handle.title = 'Перетащите, чтобы переместить';
        head.appendChild(handle);
        card.appendChild(head);

        if (dish.day) {
            const meal = dish.meal ? `, ${dish.meal.toLowerCase()}` : '';
            card.appendChild(el('div', 'day-label', `День ${dish.day}${meal}`));
        }

        const chips = el('div', 'chips');
        chips.appendChild(chip('cost', money(dish.cost)));
        chips.appendChild(chip('kcal', `${dish.calories_per_serving} ккал/порц.`));
        chips.appendChild(chip('time', `${dish.minutes} мин`));
        chips.appendChild(chip('people', `${dish.servings} порц.`));
        card.appendChild(chips);

        const badge = statusBadge(dish.allergen_check);
        if (badge) card.appendChild(badge);

        const more = el('button', 'btn btn--ghost btn--small', opened.has(item.id) ? 'Скрыть' : 'Подробнее');
        more.type = 'button';
        more.addEventListener('click', () => {
            if (opened.has(item.id)) opened.delete(item.id); else opened.add(item.id);
            node.classList.toggle('open', opened.has(item.id));
            more.textContent = opened.has(item.id) ? 'Скрыть' : 'Подробнее';
            node.style.zIndex = String(zFor(item.id));
            updateBoardSize();
        });
        card.appendChild(more);

        node.appendChild(card);
        node.appendChild(buildDetails(dish));
        node.classList.toggle('open', opened.has(item.id));
        node.classList.toggle('is-selected', selected.has(item.id));
        enableDrag(handle, item);
        return node;
    }

    // Корзина не лежит на холсте: это панель, закреплённая справа
    /** Рисует закреплённую панель корзины. */
    function renderCartPanel(cart) {
        cartPanel.innerHTML = '';
        const removedNames = (cart && cart.removed) || [];
        if (!cart || (!cart.items.length && !removedNames.length)) {
            cartPanel.hidden = true;
            return;
        }
        cartPanel.hidden = false;
        cartPanel.appendChild(el('h2', 'cart-panel__title', 'Корзина'));

        const list = el('div', 'cart-list');
        cart.items.forEach((i) => {
            const row = el('div', 'row');
            row.appendChild(el('span', `row__name${i.allergens === null ? ' warn' : ''}`, `${i.name}, ${i.qty} ${i.unit}`));
            row.appendChild(el('span', '', money(i.price)));
            const remove = el('button', 'row__x', '×');
            remove.type = 'button';
            remove.title = 'Убрать из корзины';
            remove.setAttribute('aria-label', `Убрать из корзины: ${i.name}`);
            remove.addEventListener('click', async () => {
                try {
                    applyState(await postJson(`/api/chat/${chatId}/cart-remove/`, { name: i.name }));
                } catch (err) {
                    addMessage(err.message, 'bot');
                }
            });
            row.appendChild(remove);
            list.appendChild(row);
        });
        cartPanel.appendChild(list);

        const total = el('div', 'row row--total');
        total.appendChild(el('span', '', 'Итого'));
        total.appendChild(el('span', '', money(cart.total)));
        cartPanel.appendChild(total);

        if (!cart.items.length) {
            cartPanel.appendChild(el('p', 'note', 'Все товары убраны из корзины.'));
        }
        if (removedNames.length) {
            cartPanel.appendChild(el('div', 'note', `Убрано: ${removedNames.join(', ')}`));
            const restore = el('button', 'btn btn--ghost btn--small', 'Вернуть убранное');
            restore.type = 'button';
            restore.addEventListener('click', async () => {
                try {
                    applyState(await postJson(`/api/chat/${chatId}/cart-restore/`));
                } catch (err) {
                    addMessage(err.message, 'bot');
                }
            });
            cartPanel.appendChild(restore);
        }
        if (cart.unknown && cart.unknown.length) {
            cartPanel.appendChild(el('div', 'badge badge--warn',
                `Состав неизвестен, проверьте: ${cart.unknown.join(', ')}`));
        }
        if (cart.not_found && cart.not_found.length) {
            cartPanel.appendChild(el('div', 'badge badge--warn',
                `Не найдено во ВкусВилле: ${cart.not_found.join(', ')}`));
        }

        if (!cart.items.length) return;

        if (cart.link && /^https:\/\/vkusvill\.ru\//.test(cart.link)) {
            const a = el('a', 'btn btn--small', 'Открыть корзину во ВкусВилле');
            a.href = cart.link;
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
            cartPanel.appendChild(a);
        } else {
            const btn = el('button', 'btn btn--small', 'Собрать во ВкусВилле');
            btn.type = 'button';
            btn.addEventListener('click', async () => {
                try {
                    applyState(await postJson(`/api/chat/${chatId}/cart-link/`));
                } catch (err) {
                    addMessage(err.message, 'bot');
                }
            });
            cartPanel.appendChild(btn);
        }
    }

    // ---------- перетаскивание блоков ----------

    /** Включает перетаскивание блока (или выбранной группы) за заголовок. */
    function enableDrag(handle, item) {
        handle.addEventListener('pointerdown', (event) => {
            if (event.button !== 0) return;
            event.preventDefault();
            const ids = selected.has(item.id) ? Array.from(selected) : [item.id];
            const group = ids.map((id) => ({
                item: items.find((i) => i.id === id),
                node: board.querySelector(`.item[data-id="${id}"]`),
            })).filter((g) => g.item && g.node);
            const starts = group.map((g) => ({ x: g.item.x, y: g.item.y }));
            const sx = event.clientX;
            const sy = event.clientY;
            handle.setPointerCapture(event.pointerId);
            group.forEach((g) => g.node.classList.add('is-dragging'));
            bringToFront(group.map((g) => g.item.id));

            const onMove = (e) => {
                const dx = (e.clientX - sx) / zoom;
                const dy = (e.clientY - sy) / zoom;
                group.forEach((g, i) => {
                    g.node.style.left = `${Math.max(0, starts[i].x + dx)}px`;
                    g.node.style.top = `${Math.max(0, starts[i].y + dy)}px`;
                });
                drawRopes();
                updateBoardSize();
            };
            const onUp = async () => {
                handle.removeEventListener('pointermove', onMove);
                handle.removeEventListener('pointerup', onUp);
                handle.removeEventListener('pointercancel', onUp);
                const moves = group.map((g) => {
                    g.node.classList.remove('is-dragging');
                    g.item.x = parseInt(g.node.style.left, 10) || 0;
                    g.item.y = parseInt(g.node.style.top, 10) || 0;
                    return { id: g.item.id, x: g.item.x, y: g.item.y };
                });
                try {
                    await postJson(`/api/chat/${chatId}/move/`, { moves });
                } catch (err) {
                    addMessage('Не удалось сохранить положение блоков', 'bot');
                }
            };
            handle.addEventListener('pointermove', onMove);
            handle.addEventListener('pointerup', onUp);
            handle.addEventListener('pointercancel', onUp);
        });
    }

    // ---------- перемещение самого холста (зажать ЛКМ на пустом месте) ----------

    wrap.addEventListener('pointerdown', (event) => {
        if (event.button !== 0 || event.target.closest('.item')) return;
        const rect = wrap.getBoundingClientRect();
        // клик по полосе прокрутки не считается перетаскиванием холста
        if (event.clientX - rect.left > wrap.clientWidth || event.clientY - rect.top > wrap.clientHeight) return;
        const sx = event.clientX;
        const sy = event.clientY;
        const left = wrap.scrollLeft;
        const top = wrap.scrollTop;
        wrap.setPointerCapture(event.pointerId);
        wrap.classList.add('is-panning');

        const onMove = (e) => {
            wrap.scrollLeft = left - (e.clientX - sx);
            wrap.scrollTop = top - (e.clientY - sy);
        };
        const onUp = () => {
            wrap.removeEventListener('pointermove', onMove);
            wrap.removeEventListener('pointerup', onUp);
            wrap.removeEventListener('pointercancel', onUp);
            wrap.classList.remove('is-panning');
        };
        wrap.addEventListener('pointermove', onMove);
        wrap.addEventListener('pointerup', onUp);
        wrap.addEventListener('pointercancel', onUp);
    });

    // ---------- размер холста ----------

    // Пока всё помещается, холст ровно с экран и полос прокрутки нет.
    // Если блок вышел за край, холст увеличивается, и его можно двигать.
    /** Подгоняет размер холста под положение блоков. */
    function updateBoardSize() {
        let maxX = 0;
        let maxY = 0;
        board.querySelectorAll('.item').forEach((node) => {
            const x = parseFloat(node.style.left) || 0;
            const y = parseFloat(node.style.top) || 0;
            const details = node.querySelector('.details');
            const open = node.classList.contains('open');
            const width = node.offsetWidth + (open && details ? details.offsetWidth + 10 : 0);
            const height = Math.max(node.offsetHeight, open && details ? details.offsetHeight : 0);
            maxX = Math.max(maxX, x + width);
            maxY = Math.max(maxY, y + height);
        });
        board.style.minWidth = maxX * zoom > wrap.clientWidth ? `${maxX + 24}px` : '';
        board.style.minHeight = maxY * zoom > wrap.clientHeight ? `${maxY + 24}px` : '';
    }

    // ---------- зум холста ----------

    /** Меняет масштаб холста вокруг заданной точки. */
    function setZoom(next, clientX, clientY) {
        const rect = wrap.getBoundingClientRect();
        const px = clientX === undefined ? wrap.clientWidth / 2 : clientX - rect.left;
        const py = clientY === undefined ? wrap.clientHeight / 2 : clientY - rect.top;
        // точка холста под курсором остаётся на месте
        const wx = (wrap.scrollLeft + px) / zoom;
        const wy = (wrap.scrollTop + py) / zoom;
        zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(next * 100) / 100));
        board.style.setProperty('--zoom', String(zoom));
        updateBoardSize();
        wrap.scrollLeft = wx * zoom - px;
        wrap.scrollTop = wy * zoom - py;
        writeStore(zoomKey, zoom);
    }

    wrap.addEventListener('wheel', (event) => {
        event.preventDefault();
        const delta = event.deltaMode === 1 ? event.deltaY * 33 : event.deltaY;
        setZoom(zoom * Math.exp(-delta * 0.0015), event.clientX, event.clientY);
    }, { passive: false });

    // ---------- верёвки между блюдами одного дня ----------

    // Связь как между нодами в Blender: из правого края блока в левый край следующего,
    // плавная кривая Безье с горизонтальными касательными, без провисания и узлов.
    /** Кривая Безье между двумя соседними блюдами дня. */
    function ropePath(a, b) {
        const x1 = a.left + a.width;
        const y1 = a.top + a.height / 2;
        const x2 = b.left;
        const y2 = b.top + b.height / 2;
        const reach = Math.max(60, Math.abs(x2 - x1) * 0.5);
        const path = document.createElementNS(SVG_NS, 'path');
        path.setAttribute('d', `M ${x1} ${y1} C ${x1 + reach} ${y1}, ${x2 - reach} ${y2}, ${x2} ${y2}`);
        path.setAttribute('class', 'rope');
        return path;
    }

    /** Положение и размер блока. */
    function box(node) {
        return {
            left: parseFloat(node.style.left) || 0,
            top: parseFloat(node.style.top) || 0,
            width: node.offsetWidth,
            height: node.offsetHeight,
        };
    }

    /** Перерисовывает связи между блюдами одного дня. */
    function drawRopes() {
        while (ropes.firstChild) ropes.removeChild(ropes.firstChild);
        const days = new Map();
        items.forEach((item) => {
            if (item.kind !== 'dish' || !item.data.day) return;
            if (!days.has(item.data.day)) days.set(item.data.day, []);
            days.get(item.data.day).push(item.id);
        });
        days.forEach((ids) => {
            for (let i = 0; i < ids.length - 1; i += 1) {
                const a = board.querySelector(`.item[data-id="${ids[i]}"]`);
                const b = board.querySelector(`.item[data-id="${ids[i + 1]}"]`);
                if (a && b) ropes.appendChild(ropePath(box(a), box(b)));
            }
        });
    }

    // ---------- выбор блоков и контекстное меню ----------

    /** Синхронизирует галочки и подсветку выбранных блоков. */
    function syncSelection() {
        board.querySelectorAll('.item').forEach((node) => {
            const id = Number(node.dataset.id);
            const checked = selected.has(id);
            node.classList.toggle('is-selected', checked);
            const checkbox = node.querySelector('.check input');
            if (checkbox) checkbox.checked = checked;
        });
    }

    /** Скрывает контекстное меню. */
    function hideMenu() {
        menu.hidden = true;
    }

    /** Показывает контекстное меню у курсора. */
    function showMenu(x, y) {
        menuInfo.textContent = `Выбрано блюд: ${selected.size}`;
        menu.hidden = false;
        menu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - menu.offsetWidth - 8))}px`;
        menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - menu.offsetHeight - 8))}px`;
        const first = menu.querySelector('button');
        if (first) first.focus();
    }

    wrap.addEventListener('contextmenu', (event) => {
        event.preventDefault(); // вместо стандартного меню браузера
        const node = event.target.closest('.item');
        if (node) {
            const item = items.find((i) => i.id === Number(node.dataset.id));
            if (item && item.kind === 'dish' && !selected.has(item.id)) {
                selected.clear();
                selected.add(item.id);
                syncSelection();
            }
        }
        if (!selected.size) {
            hideMenu();
            return;
        }
        showMenu(event.clientX, event.clientY);
    });

    document.addEventListener('pointerdown', (event) => {
        if (!menu.hidden && !menu.contains(event.target)) hideMenu();
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') hideMenu();
    });
    window.addEventListener('blur', hideMenu);
    wrap.addEventListener('scroll', hideMenu);

    menu.addEventListener('click', async (event) => {
        const button = event.target.closest('button[data-action]');
        if (!button) return;
        const action = button.dataset.action;
        hideMenu();
        if (action === 'clear') {
            selected.clear();
            syncSelection();
        } else if (action === 'delete') {
            try {
                applyState(await postJson(`/api/chat/${chatId}/delete-items/`, { ids: Array.from(selected) }));
            } catch (err) {
                addMessage(err.message, 'bot');
            }
        } else if (action === 'edit') {
            editInput.value = '';
            editDialog.showModal();
            editInput.focus();
        }
    });

    // ---------- панели (история чатов и текущий чат) ----------

    const panels = readStore('aichef-panels', { history: true, chat: true });

    /** Показывает или скрывает боковые панели и запоминает выбор. */
    function applyPanels() {
        sidebar.hidden = !panels.history;
        chatPanel.hidden = !panels.chat;
        toggleHistory.setAttribute('aria-pressed', String(panels.history));
        toggleChat.setAttribute('aria-pressed', String(panels.chat));
        writeStore('aichef-panels', panels);
        updateBoardSize();
    }

    toggleHistory.addEventListener('click', () => {
        panels.history = !panels.history;
        applyPanels();
    });
    toggleChat.addEventListener('click', () => {
        panels.chat = !panels.chat;
        applyPanels();
    });
    window.addEventListener('resize', updateBoardSize);

    // ---------- отрисовка холста ----------

    /** Перерисовывает холст, корзину и окно подтверждения. */
    function render() {
        const ids = new Set(items.map((i) => i.id));
        Array.from(selected).forEach((id) => { if (!ids.has(id)) selected.delete(id); });
        Array.from(opened).forEach((id) => { if (!ids.has(id)) opened.delete(id); });

        const cartItem = items.find((i) => i.kind === 'cart');
        renderCartPanel(cartItem ? cartItem.data : null);

        board.querySelectorAll('.item').forEach((node) => node.remove());
        items.filter((i) => i.kind !== 'cart').forEach((item) => {
            const node = buildDishNode(item);
            node.dataset.id = item.id;
            node.style.left = `${item.x}px`;
            node.style.top = `${item.y}px`;
            node.style.zIndex = String(zFor(item.id));
            board.appendChild(node);
        });
        drawRopes();
        updateBoardSize();
        showPending();
    }

    // ---------- подтверждения ----------

    /** Строка списка для окна подтверждения. */
    function line(text) {
        return el('li', '', text);
    }

    /** Показывает окно подтверждения для первого ожидающего действия. */
    function showPending() {
        if (!pending.length) {
            currentPending = null;
            if (confirmDialog.open) confirmDialog.close();
            return;
        }
        const p = pending[0];
        currentPending = p;
        confirmTitle.textContent = PENDING_TITLES[p.kind] || 'Подтвердите действие';
        confirmBody.innerHTML = '';
        confirmBody.appendChild(el('p', '', p.text));

        const ul = el('ul', 'diff');
        if (p.kind === 'edit') {
            p.summary.forEach((s) => {
                ul.appendChild(line(`${s.title}: ${s.before.servings} → ${s.after.servings} порц.`
                    + (s.after.title !== s.before.title ? `, теперь «${s.after.title}»` : '')));
                ul.appendChild(line(`Стоимость: ${money(s.before.cost)} → ${money(s.after.cost)}`));
                ul.appendChild(line(`Калории: ${s.before.calories_per_serving} → ${s.after.calories_per_serving} ккал/порц.`));
                ul.appendChild(line(`Время: ${s.before.minutes} → ${s.after.minutes} мин`));
            });
        } else if (p.kind === 'delete' || p.kind === 'cart_link') {
            p.summary.slice(0, 20).forEach((s) => ul.appendChild(line(s.title)));
        }
        if (ul.children.length) confirmBody.appendChild(ul);
        if (!confirmDialog.open) confirmDialog.showModal();
    }

    /** Отправляет решение по ожидающему действию (confirm или reject). */
    async function resolvePending(action) {
        if (!currentPending) return;
        confirmAccept.disabled = true;
        confirmReject.disabled = true;
        try {
            applyState(await postJson(`/api/pending/${currentPending.id}/${action}/`));
        } catch (err) {
            addMessage(err.message, 'bot');
        } finally {
            confirmAccept.disabled = false;
            confirmReject.disabled = false;
        }
    }

    confirmAccept.addEventListener('click', () => resolvePending('confirm'));
    confirmReject.addEventListener('click', () => resolvePending('reject'));
    // Окно нельзя закрыть Esc: нужно явно подтвердить или отклонить
    confirmDialog.addEventListener('cancel', (event) => event.preventDefault());

    // ---------- состояние ----------

    /** Применяет ответ сервера: сообщение, название, блоки и подтверждения. */
    function applyState(payload) {
        if (payload.reply) addMessage(payload.reply, 'bot');
        if (payload.chat_title) {
            const active = document.querySelector('.chat-list__row.is-active a');
            if (active) active.textContent = payload.chat_title;
            document.title = `${payload.chat_title} · AiChef`;
        }
        if (payload.items) items = payload.items;
        if (payload.pending) pending = payload.pending;
        render();
    }

    // ---------- события ----------

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const text = input.value.trim();
        if (!text) return;
        input.value = '';
        addMessage(text, 'user');
        try {
            applyState(await postJson(`/api/chat/${chatId}/message/`, { message: text }));
        } catch (err) {
            addMessage(err.message, 'bot');
        }
    });

    document.getElementById('edit-cancel').addEventListener('click', () => editDialog.close());
    editForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const instruction = editInput.value.trim();
        if (!instruction) return;
        editDialog.close();
        try {
            applyState(await postJson(`/api/chat/${chatId}/edit-items/`, {
                ids: Array.from(selected),
                instruction,
            }));
        } catch (err) {
            addMessage(err.message, 'bot');
        }
    });

    // ---------- старт ----------

    data.messages.forEach((m) => addMessage(m.text, m.role === 'user' ? 'user' : 'bot'));
    applyPanels();
    setZoom(Number(readStore(zoomKey, 1)) || 1);
    render();
})();
