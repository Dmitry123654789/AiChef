(() => {
    const { el, postJson, markdown, confirmBox } = window.AiChef;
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
    const toggleCart = document.getElementById('toggle-cart');
    const editDialog = document.getElementById('edit-dialog');
    const editForm = document.getElementById('edit-form');
    const editInput = document.getElementById('edit-input');

    const ALLERGEN_LABELS = data.allergen_labels;
    const PENDING_TEXTS = {
        delete: ['Удалить блюда?', 'Удалить', 'Оставить'],
        edit: ['Применить изменения?', 'Применить', 'Не менять'],
        memory_write: ['Запомнить для всех чатов?', 'Запомнить', 'Не запоминать'],
        cart_link: ['Собрать корзину во ВкусВилле?', 'Собрать', 'Не сейчас'],
    };

    let items = data.state.items;
    let pending = data.state.pending;
    let shown = null;
    const selected = new Set();
    const opened = new Set();
    let hasCart = false;
    let job = null;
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
        }
    }

    const PAD = 600;
    const MIN_ZOOM = 0.3;
    const MAX_ZOOM = 2;
    const zoomKey = `aichef-zoom-${chatId}`;
    let zoom = 1;

    const zKey = `aichef-z-${chatId}`;
    const zMap = readStore(zKey, {});
    let zTop = Object.values(zMap).reduce((m, v) => Math.max(m, Number(v) || 0), 1);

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

    /** Метка под сообщением: сегодня — время, в этом году — дата, раньше — дата и год. */
    function timeLabel(sent) {
        const now = new Date();
        const day = sent.toLocaleDateString('ru-RU');
        let short = day;
        if (sent.toDateString() === now.toDateString()) {
            short = sent.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
        } else if (sent.getFullYear() === now.getFullYear()) {
            short = sent.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' });
        }
        const label = el('time', 'msg-time', short);
        label.dateTime = sent.toISOString();
        label.title = `${day} ${sent.toLocaleTimeString('ru-RU')}`;
        return label;
    }

    /** Добавляет сообщение с меткой времени в лог чата. */
    function addMessage(text, role, sent = new Date()) {
        const message = el('div', `msg msg--${role}`, role === 'bot' ? null : text);
        if (role === 'bot') markdown(message, text);
        const row = el('div', `msg-row msg-row--${role}`);
        row.append(message, timeLabel(sent));
        log.appendChild(row);
        log.scrollTop = log.scrollHeight;
        return row;
    }

    /** Запрос к серверу: применяет ответ или показывает ошибку в чате. */
    async function send(url, body) {
        try {
            applyState(await postJson(url, body));
        } catch (err) {
            addMessage(err.message, 'bot');
        }
    }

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
            row.appendChild(el('td', '', ing.qty ? `${ing.qty} ${ing.unit}` : ing.unit));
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

    /** Приводит карточку в соответствие с тем, открыто ли у неё «Подробнее». */
    function syncOpened(node) {
        const id = Number(node.dataset.id);
        const open = opened.has(id);
        node.classList.toggle('open', open);
        node.querySelector('.item__more').textContent = open ? 'Скрыть' : 'Подробнее';
        node.style.zIndex = String(zFor(id));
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

        const more = el('button', 'btn btn--ghost btn--small item__more');
        more.type = 'button';
        more.addEventListener('click', () => {
            const open = !opened.has(item.id);
            opened.clear();
            if (open) opened.add(item.id);
            board.querySelectorAll('.item').forEach(syncOpened);
            updateBoardSize();
        });
        card.appendChild(more);

        node.appendChild(card);
        node.appendChild(buildDetails(dish));
        node.dataset.id = item.id;
        syncOpened(node);
        node.classList.toggle('is-selected', selected.has(item.id));
        enableDrag(handle, item);
        return node;
    }

    const BUY_UNITS = { 'шт': 'уп.', 'кг': 'кг.', 'л': 'л.' };
    const starred = (i) => i.price !== null && Boolean(i.buy) && i.buy_unit !== 'шт';

    let cartBusy = false;

    /** Кнопка сборки: во время запроса вместо надписи крутится индикатор и нажать нельзя. */
    function paintBuild(btn) {
        btn.disabled = cartBusy;
        btn.setAttribute('aria-busy', String(cartBusy));
        btn.setAttribute('aria-label', 'Собрать во ВкусВилле');
        btn.replaceChildren(cartBusy ? el('span', 'spinner') : 'Собрать во ВкусВилле');
    }

    /** Меняет состояние сборки корзины. */
    function setCartBusy(busy) {
        cartBusy = busy;
        const btn = cartPanel.querySelector('.cart-panel__build');
        if (btn) paintBuild(btn);
        lockActions();
    }

    /** Рисует закреплённую панель корзины. */
    function renderCartPanel(cart) {
        cartPanel.innerHTML = '';
        const removedNames = (cart && cart.removed) || [];
        hasCart = Boolean(cart && (cart.items.length || removedNames.length));
        applyCart();
        if (!hasCart) return;

        const header = el('div', 'cart-panel__head');
        header.appendChild(el('h2', 'cart-panel__title', 'Корзина'));
        const hide = el('button', 'row__x');
        hide.type = 'button';
        hide.title = 'Скрыть корзину';
        hide.setAttribute('aria-label', 'Скрыть корзину');
        const icon = document.createElementNS(SVG_NS, 'svg');
        const path = document.createElementNS(SVG_NS, 'path');
        Object.entries({ viewBox: '0 0 24 24', width: 20, height: 20, fill: 'none', stroke: 'currentColor',
            'stroke-width': 2 }).forEach(([k, v]) => icon.setAttribute(k, v));
        path.setAttribute('d', 'M9 6l6 6-6 6');
        icon.appendChild(path);
        hide.appendChild(icon);
        hide.addEventListener('click', toggleCartPanel);
        header.appendChild(hide);
        cartPanel.appendChild(header);

        const list = el('div', 'cart-list');
        cart.items.forEach((i) => {
            const row = el('div', 'row');
            row.appendChild(el('span', `row__name${i.allergens === null ? ' warn' : ''}`, `${i.name}, ${i.amount || `${i.qty} ${i.unit}`}`));
            if (i.buy) {
                const unit = BUY_UNITS[i.buy_unit] || i.buy_unit || '';
                row.firstChild.appendChild(el('div', 'note', `Купить: ${i.buy} ${unit}`));
            }
            row.appendChild(el('span', '', `${money(i.price)}${starred(i) ? '*' : ''}`));
            const remove = el('button', 'row__x', '×');
            remove.type = 'button';
            remove.title = 'Убрать из корзины';
            remove.setAttribute('aria-label', `Убрать из корзины: ${i.name}`);
            remove.addEventListener('click', async () => {
                await send(`/api/chat/${chatId}/cart-remove/`, { name: i.name });
            });
            row.appendChild(remove);
            list.appendChild(row);
        });
        cartPanel.appendChild(list);

        const total = el('div', 'row row--total');
        total.appendChild(el('span', '', 'Итого'));
        total.appendChild(el('span', '', money(cart.total)));
        cartPanel.appendChild(total);
        if (cart.items.some(starred)) {
            cartPanel.appendChild(el('p', 'note', '* Цена за нужное количество продукта. '
                + 'Реальная цена может быть больше, если взять меньше нельзя.'));
        }

        if (!cart.items.length) {
            cartPanel.appendChild(el('p', 'note', 'Все товары убраны из корзины.'));
        }
        if (removedNames.length) {
            cartPanel.appendChild(el('div', 'note', `Убрано: ${removedNames.join(', ')}`));
            const restore = el('button', 'btn btn--ghost btn--small', 'Вернуть убранное');
            restore.type = 'button';
            restore.addEventListener('click', async () => {
                await send(`/api/chat/${chatId}/cart-restore/`);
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

        const links = (cart.links && cart.links.length ? cart.links : [cart.link])
            .filter((href) => href && /^https:\/\/(www\.)?vkusvill\.ru\//.test(href));
        if (links.length) {
            links.forEach((href, n) => {
                const a = el('a', 'btn btn--small', links.length > 1
                    ? `Открыть часть ${n + 1} из ${links.length}` : 'Открыть корзину во ВкусВилле');
                a.href = href;
                a.target = '_blank';
                a.rel = 'noopener noreferrer';
                cartPanel.appendChild(a);
            });
        } else {
            const btn = el('button', 'btn btn--small cart-panel__build');
            btn.type = 'button';
            paintBuild(btn);
            btn.addEventListener('click', async () => {
                setCartBusy(true);
                await send(`/api/chat/${chatId}/cart-link/`);
                setCartBusy(false);
            });
            cartPanel.appendChild(btn);
        }
    }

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
                    g.node.style.left = `${Math.max(0, starts[i].x + PAD + dx)}px`;
                    g.node.style.top = `${Math.max(0, starts[i].y + PAD + dy)}px`;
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
                    g.item.x = (parseInt(g.node.style.left, 10) || 0) - PAD;
                    g.item.y = (parseInt(g.node.style.top, 10) || 0) - PAD;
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

    wrap.addEventListener('pointerdown', (event) => {
        if (event.button !== 0 || event.target.closest('.item')) return;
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
        board.style.minWidth = `${Math.max(maxX, PAD + wrap.clientWidth / zoom) + PAD}px`;
        board.style.minHeight = `${Math.max(maxY, PAD + wrap.clientHeight / zoom) + PAD}px`;
    }

    /** Меняет масштаб холста вокруг заданной точки. */
    function setZoom(next, clientX, clientY) {
        const rect = wrap.getBoundingClientRect();
        const px = clientX === undefined ? wrap.clientWidth / 2 : clientX - rect.left;
        const py = clientY === undefined ? wrap.clientHeight / 2 : clientY - rect.top;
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
        lockActions();
        menu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - menu.offsetWidth - 8))}px`;
        menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - menu.offsetHeight - 8))}px`;
        const first = menu.querySelector('button');
        if (first) first.focus();
    }

    wrap.addEventListener('contextmenu', (event) => {
        event.preventDefault();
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
            await ask(`Удалить ${selectedNames()}`, 'delete-items', { ids: Array.from(selected) });
        } else if (action === 'edit') {
            editInput.value = '';
            editDialog.showModal();
            editInput.focus();
        }
    });

    const panels = readStore('aichef-panels', { history: true, chat: true });

    /** Показывает или скрывает боковые панели и запоминает выбор. */
    function applyPanels() {
        sidebar.hidden = !panels.history;
        chatPanel.hidden = !panels.chat;
        toggleHistory.setAttribute('aria-pressed', String(panels.history));
        toggleChat.setAttribute('aria-pressed', String(panels.chat));
        writeStore('aichef-panels', panels);
        applyCart();
    }

    /** Показывает корзину, а скрытую — кнопку для её возврата. */
    function applyCart() {
        const shownCart = panels.cart !== false;
        cartPanel.hidden = !hasCart || !shownCart;
        toggleCart.hidden = !hasCart || shownCart;
        updateBoardSize();
    }

    /** Скрывает или возвращает корзину. */
    function toggleCartPanel() {
        panels.cart = panels.cart === false;
        applyPanels();
    }
    toggleCart.addEventListener('click', toggleCartPanel);

    toggleHistory.addEventListener('click', () => {
        panels.history = !panels.history;
        applyPanels();
    });
    toggleChat.addEventListener('click', () => {
        panels.chat = !panels.chat;
        applyPanels();
    });
    window.addEventListener('resize', updateBoardSize);

    const widths = readStore('aichef-widths', {});

    document.querySelectorAll('.splitter').forEach((splitter) => {
        const side = splitter.dataset.side === 'right' ? -1 : 1;
        const panel = side > 0 ? splitter.previousElementSibling : splitter.nextElementSibling;
        const resize = (width) => {
            const max = Math.min(Number(splitter.dataset.max), window.innerWidth * 0.45);
            widths[panel.id] = Math.round(Math.max(Number(splitter.dataset.min), Math.min(width, max)));
            panel.style.flexBasis = `${widths[panel.id]}px`;
            updateBoardSize();
        };
        if (widths[panel.id]) resize(widths[panel.id]);
        splitter.addEventListener('pointerdown', (event) => {
            if (event.button !== 0) return;
            event.preventDefault();
            splitter.setPointerCapture(event.pointerId);
            const start = panel.offsetWidth - side * event.clientX;
            const onMove = (e) => resize(start + side * e.clientX);
            const onUp = () => {
                splitter.removeEventListener('pointermove', onMove);
                writeStore('aichef-widths', widths);
            };
            splitter.addEventListener('pointermove', onMove);
            splitter.addEventListener('lostpointercapture', onUp, { once: true });
        });
        splitter.addEventListener('keydown', (event) => {
            const step = { ArrowLeft: -20, ArrowRight: 20 }[event.key];
            if (!step) return;
            event.preventDefault();
            resize(panel.offsetWidth + side * step);
            writeStore('aichef-widths', widths);
        });
    });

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
            node.style.left = `${item.x + PAD}px`;
            node.style.top = `${item.y + PAD}px`;
            board.appendChild(node);
        });
        drawRopes();
        updateBoardSize();
        lockActions();
        showPending();
    }

    /** Строка «было → стало» для добавления, удаления или изменения блюда. */
    function changeText({ before, after }) {
        const dish = after || before;
        const place = `День ${dish.day}, ${dish.meal}`;
        if (!before) return `${place}: добавить «${after.title}», ${after.servings} порц., ${money(after.cost)}`;
        if (!after) return `${place}: удалить «${before.title}»`;
        const title = before.title === after.title ? `«${after.title}»` : `«${before.title}» → «${after.title}»`;
        return `${place}: ${title}; ${before.servings} → ${after.servings} порц.; `
            + `${money(before.cost)} → ${money(after.cost)}; `
            + `${before.calories_per_serving} → ${after.calories_per_serving} ккал/порц.; `
            + `${before.minutes} → ${after.minutes} мин`;
    }

    /** Показывает окно подтверждения для первого ожидающего действия. */
    async function showPending() {
        const p = pending[0];
        if (shown && p && shown.id === p.id) return;
        if (shown) shown.close();
        shown = null;
        if (!p) return;

        const [title, accept, reject] = PENDING_TEXTS[p.kind] || ['Подтвердите действие'];
        const content = el('div');
        content.appendChild(el('p', '', p.text));
        const ul = el('ul', 'diff');
        if (p.kind === 'edit') {
            p.summary.forEach((s) => ul.appendChild(el('li', '', changeText(s))));
        } else if (p.kind === 'delete' || p.kind === 'cart_link') {
            p.summary.slice(0, 20).forEach((s) => ul.appendChild(el('li', '', s.title)));
        }
        if (ul.children.length) content.appendChild(ul);

        const box = confirmBox({ title, content, accept, reject, danger: p.kind === 'delete' });
        shown = { id: p.id, close: box.close };
        const action = await box.result ? 'confirm' : 'reject';
        if (action === 'confirm' && p.kind === 'edit') {
            selected.clear();
            syncSelection();
        }
        const building = p.kind === 'cart_link';
        if (building && action === 'confirm') setCartBusy(true);
        try {
            const payload = await postJson(`/api/pending/${p.id}/${action}/`);
            if (building) cartBusy = false;
            applyState(payload);
        } catch (err) {
            if (building) setCartBusy(false);
            addMessage(err.message, 'bot');
            shown = null;
            showPending();
        }
    }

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

    const STAGES = {
        profile: 'Модель разбирает ваш запрос…',
        plan: 'Планируется меню…',
        cart: 'Собирается корзина товаров…',
        check: 'Проверяется результат…',
        retry: 'Повторная попытка собрать меню…',
        reply: 'Модель пишет ответ…',
    };
    const sendButton = document.getElementById('chat-send');
    const LOCKED = '#context-menu [data-action="edit"], #context-menu [data-action="delete"], '
        + '.cart-list .row__x, #cart-panel button.btn';

    /** Отключает изменение и удаление через интерфейс, пока идёт запрос. */
    function lockActions() {
        document.querySelectorAll(LOCKED).forEach((button) => {
            button.disabled = Boolean(job) || (cartBusy && Boolean(button.closest('#cart-panel')));
        });
    }

    /** Названия выделенных блюд для сообщения в чате. */
    function selectedNames() {
        return items.filter((i) => selected.has(i.id))
            .map((i) => `«${i.title}» (день ${i.data.day})`).join(', ');
    }

    /** Значок и подпись кнопки: отправка или остановка. */
    function setBusy(busy) {
        const label = busy ? 'Остановить' : 'Отправить';
        sendButton.classList.toggle('is-busy', busy);
        sendButton.title = label;
        sendButton.setAttribute('aria-label', label);
        lockActions();
    }

    /** Убирает индикатор, если генерация ещё текущая. */
    function finish(done) {
        if (job !== done) return;
        clearInterval(done.timer);
        done.status.remove();
        job = null;
        setBusy(false);
    }

    /** С первым запросом чат сразу появляется в списке; возвращает отмену на случай остановки. */
    function revealChat(text) {
        const row = document.querySelector('.chat-list__row.is-active');
        if (!row.hidden) return () => {};
        const button = document.getElementById('new-chat');
        const link = row.querySelector('a');
        const title = link.textContent;
        link.textContent = text.slice(0, 60);
        row.hidden = false;
        button.disabled = false;
        row.parentElement.prepend(row);
        row.querySelector('form').dataset.confirm = `Удалить чат «${link.textContent}» вместе с его холстом?`;
        return () => {
            row.hidden = true;
            button.disabled = true;
            link.textContent = title;
        };
    }

    /** Показывает реплику и этапы, пока сервер работает. */
    function startJob(text, id) {
        const current = { id };
        current.bubble = addMessage(text, 'user', new Date(parseInt(id, 10)));
        current.status = el('div', 'msg msg--bot status');
        current.status.setAttribute('role', 'status');
        const label = el('span', '', STAGES.profile);
        current.status.append(el('span', 'spinner'), label);
        log.appendChild(current.status);
        log.scrollTop = log.scrollHeight;
        job = current;
        setBusy(true);
        current.timer = setInterval(async () => {
            try {
                const { stage, running } = await (await fetch(`/api/progress/${current.id}/`)).json();
                if (STAGES[stage]) label.textContent = STAGES[stage];
                if (current.resumed && !running) window.location.reload();
            } catch (err) {
            }
        }, 700);
        return current;
    }

    /** Отправляет запрос чата: реплику или действие над выделенными блюдами. */
    async function ask(text, path = 'message', extra = {}) {
        if (job) return;
        const current = startJob(text, `${Date.now()}-${Math.random().toString(36).slice(2)}`);
        current.undo = revealChat(text);
        try {
            const reply = await postJson(`/api/chat/${chatId}/${path}/`,
                { ...extra, message: text, request_id: current.id });
            if (job !== current || reply.cancelled) return;
            finish(current);
            applyState(reply);
        } catch (err) {
            if (job === current) addMessage(err.message, 'bot');
        } finally {
            finish(current);
        }
    }

    /** Останавливает генерацию; реплика убирается, в чате ничего не меняется. */
    async function stop() {
        const current = job;
        try {
            const { cancelled } = await postJson(`/api/progress/${current.id}/cancel/`);
            if (cancelled && job === current) {
                current.bubble.remove();
                finish(current);
                if (current.resumed) window.location.reload();
                else current.undo();
            }
        } catch (err) {
            addMessage('Не удалось остановить генерацию', 'bot');
        }
    }

    sendButton.addEventListener('click', (event) => {
        if (!job) return;
        event.preventDefault();
        stop();
    });

    /** Высота поля растёт до предела из CSS (3 строки), дальше включается прокрутка. */
    function fitInput() {
        input.style.height = 'auto';
        input.style.height = `${input.scrollHeight + input.offsetHeight - input.clientHeight}px`;
    }

    input.addEventListener('input', fitInput);
    new ResizeObserver(fitInput).observe(chatPanel);
    input.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
        event.preventDefault();
        form.requestSubmit();
    });

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const text = input.value.trim();
        if (!text || job) return;
        input.value = '';
        fitInput();
        await ask(text);
    });

    document.getElementById('edit-cancel').addEventListener('click', () => editDialog.close());
    editForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const instruction = editInput.value.trim();
        if (!instruction) return;
        editDialog.close();
        await ask(`Изменить ${selectedNames()}: ${instruction}`, 'edit-items',
            { ids: Array.from(selected), instruction });
    });

    data.messages.forEach((m) => addMessage(m.text, m.role === 'user' ? 'user' : 'bot', new Date(m.created)));
    if (data.running) startJob(data.running.text, data.running.id).resumed = true;
    applyPanels();
    setZoom(Number(readStore(zoomKey, 1)) || 1);
    render();
    const blocks = items.filter((i) => i.kind !== 'cart');
    wrap.scrollLeft = (PAD + Math.min(0, ...blocks.map((i) => i.x - 24))) * zoom;
    wrap.scrollTop = (PAD + Math.min(0, ...blocks.map((i) => i.y - 24))) * zoom;
})();
