/* Portfolio Custom Admin Panel — Interactive Controls */
(function () {
    'use strict';

    function getCookie(name) {
        const match = document.cookie.match(new RegExp('(^|;\\s*)' + name + '=([^;]*)'));
        return match ? decodeURIComponent(match[2]) : '';
    }

    function showToast(message, type) {
        let host = document.getElementById('dash-toasts');
        if (!host) {
            host = document.createElement('div');
            host.id = 'dash-toasts';
            host.className = 'dash-toasts';
            document.body.appendChild(host);
        }
        const iconMap = {
            success: 'fa-solid fa-circle-check text-emerald-400',
            error: 'fa-solid fa-circle-exclamation text-red-400',
            info: 'fa-solid fa-circle-info text-sky-400',
        };
        const toast = document.createElement('div');
        toast.className = 'dash-toast';
        toast.innerHTML = `<i class="${iconMap[type] || iconMap.info}"></i><span></span>`;
        toast.querySelector('span').textContent = message;
        host.appendChild(toast);
        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transition = 'opacity 0.25s ease';
            setTimeout(() => toast.remove(), 260);
        }, 3200);
    }

    // ------------------------------------------------------------------
    // Theme Toggle (Dark / Light)
    // ------------------------------------------------------------------
    function initTheme() {
        const root = document.documentElement;
        const btn = document.getElementById('dash-theme-toggle');
        if (!btn) return;

        function syncIcon(theme) {
            const icon = btn.querySelector('i');
            if (icon) {
                icon.className = theme === 'light' ? 'fa-solid fa-moon' : 'fa-solid fa-sun';
            }
            btn.setAttribute('aria-pressed', String(theme === 'light'));
            btn.setAttribute('title', theme === 'light' ? 'Switch to dark mode' : 'Switch to light mode');
        }

        syncIcon(root.dataset.theme || 'dark');

        btn.addEventListener('click', () => {
            const next = root.dataset.theme === 'light' ? 'dark' : 'light';
            root.dataset.theme = next;
            localStorage.setItem('dashboard-theme', next);
            syncIcon(next);
            window.dispatchEvent(new CustomEvent('dashboard:themechange', { detail: { theme: next } }));
        });
    }

    // ------------------------------------------------------------------
    // Sidebar Drawer + Desktop Collapse + Module Filter
    // ------------------------------------------------------------------
    function initSidebar() {
        const sidebar = document.getElementById('dash-sidebar');
        const backdrop = document.getElementById('dash-backdrop');
        const openBtn = document.getElementById('dash-open-sidebar');
        const closeBtn = document.getElementById('dash-close-sidebar');
        const collapseBtn = document.getElementById('dash-collapse-sidebar');
        const searchInput = document.getElementById('dash-sidebar-filter');

        function setMobileOpen(open) {
            if (!sidebar || !backdrop) return;
            sidebar.classList.toggle('is-open', open);
            backdrop.classList.toggle('hidden', !open);
        }

        if (openBtn) openBtn.addEventListener('click', () => setMobileOpen(true));
        if (closeBtn) closeBtn.addEventListener('click', () => setMobileOpen(false));
        if (backdrop) backdrop.addEventListener('click', () => setMobileOpen(false));

        if (localStorage.getItem('dashboard-sidebar-collapsed') === 'true') {
            document.body.classList.add('sidebar-collapsed');
        }

        if (collapseBtn) {
            collapseBtn.addEventListener('click', () => {
                const collapsed = document.body.classList.toggle('sidebar-collapsed');
                localStorage.setItem('dashboard-sidebar-collapsed', String(collapsed));
            });
        }

        if (searchInput) {
            searchInput.addEventListener('input', () => {
                const q = searchInput.value.trim().toLowerCase();
                document.querySelectorAll('[data-nav-group]').forEach((group) => {
                    let visibleCount = 0;
                    group.querySelectorAll('[data-nav-label]').forEach((item) => {
                        const match = !q || item.dataset.navLabel.toLowerCase().includes(q);
                        item.style.display = match ? '' : 'none';
                        if (match) visibleCount += 1;
                    });
                    group.style.display = visibleCount > 0 ? '' : 'none';
                });
            });
        }
    }

    // ------------------------------------------------------------------
    // Command Palette (Ctrl+K / Cmd+K)
    // ------------------------------------------------------------------
    function initCommandPalette() {
        const dialog = document.getElementById('dash-cmd-dialog');
        const trigger = document.getElementById('dash-cmd-trigger');
        const input = document.getElementById('dash-cmd-input');
        const closeBtn = document.getElementById('dash-cmd-close');
        if (!dialog || !input) return;

        function openPalette() {
            if (!dialog.open) dialog.showModal();
            input.value = '';
            filterItems('');
            setTimeout(() => input.focus(), 20);
        }

        function filterItems(q) {
            const needle = q.trim().toLowerCase();
            dialog.querySelectorAll('[data-cmd-item]').forEach((el) => {
                const hay = (el.dataset.cmdSearch || '').toLowerCase();
                el.style.display = !needle || hay.includes(needle) ? '' : 'none';
            });
        }

        if (trigger) trigger.addEventListener('click', openPalette);
        if (closeBtn) closeBtn.addEventListener('click', () => dialog.close());
        dialog.addEventListener('click', (e) => {
            if (e.target === dialog) dialog.close();
        });
        input.addEventListener('input', () => filterItems(input.value));

        document.addEventListener('keydown', (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
                e.preventDefault();
                openPalette();
            }
        });
    }

    // ------------------------------------------------------------------
    // Auto-Slug Generator
    // ------------------------------------------------------------------
    function slugify(value) {
        return value
            .toLowerCase()
            .trim()
            .replace(/[^a-z0-9\s-]/g, '')
            .replace(/\s+/g, '-')
            .replace(/-+/g, '-');
    }

    function initAutoSlug() {
        document.querySelectorAll('[data-slug-source]').forEach((source) => {
            const target = document.getElementById(source.dataset.slugSource);
            if (!target) return;
            let locked = Boolean(target.value.trim());
            target.addEventListener('input', () => {
                locked = true;
            });
            source.addEventListener('input', () => {
                if (!locked) {
                    target.value = slugify(source.value);
                }
            });
        });
    }

    // ------------------------------------------------------------------
    // Drag-and-Drop File & Image Upload Dropzones
    // ------------------------------------------------------------------
    function formatBytes(bytes) {
        if (!bytes) return '';
        if (bytes < 1024) return bytes + ' B';
        if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
        return (bytes / 1048576).toFixed(2) + ' MB';
    }

    function initDropzones() {
        document.querySelectorAll('[data-dropzone]').forEach((zone) => {
            const input = zone.querySelector('input[type="file"]');
            const previewBox = zone.querySelector('[data-dropzone-preview]');
            const metaBox = zone.querySelector('[data-dropzone-meta]');
            const isImage = zone.dataset.uploadType === 'image';
            if (!input) return;

            ['dragenter', 'dragover'].forEach((evt) => {
                zone.addEventListener(evt, (e) => {
                    e.preventDefault();
                    zone.classList.add('is-dragover');
                });
            });
            ['dragleave', 'drop'].forEach((evt) => {
                zone.addEventListener(evt, (e) => {
                    e.preventDefault();
                    zone.classList.remove('is-dragover');
                });
            });
            zone.addEventListener('drop', (e) => {
                if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
                    input.files = e.dataTransfer.files;
                    input.dispatchEvent(new Event('change', { bubbles: true }));
                }
            });

            input.addEventListener('change', () => {
                const file = input.files && input.files[0];
                if (!file) return;
                if (metaBox) {
                    metaBox.textContent = `${file.name} (${formatBytes(file.size)})`;
                }
                if (isImage && file.type.startsWith('image/') && previewBox) {
                    const reader = new FileReader();
                    reader.onload = (ev) => {
                        previewBox.innerHTML = `<img src="${ev.target.result}" alt="Preview">`;
                        previewBox.classList.remove('hidden');
                    };
                    reader.readAsDataURL(file);
                } else if (previewBox) {
                    previewBox.innerHTML = `<div class="inline-flex items-center gap-2 px-3 py-2 rounded-lg dash-surface-subtle text-xs font-mono"><i class="fa-solid fa-file-lines text-accent"></i><span></span></div>`;
                    previewBox.querySelector('span').textContent = file.name;
                    previewBox.classList.remove('hidden');
                }
            });
        });
    }

    // ------------------------------------------------------------------
    // Self-Contained WYSIWYG Rich-Text Editor
    // ------------------------------------------------------------------
    function initRichTextEditors() {
        document.querySelectorAll('textarea[data-richtext="true"]').forEach((textarea) => {
            if (textarea.dataset.rteReady) return;
            textarea.dataset.rteReady = 'true';

            const wrapper = document.createElement('div');
            wrapper.className = 'rte-wrapper';

            const toolbar = document.createElement('div');
            toolbar.className = 'rte-toolbar';

            const editor = document.createElement('div');
            editor.className = 'rte-editor';
            editor.contentEditable = 'true';
            editor.dataset.placeholder = textarea.getAttribute('placeholder') || 'Start writing...';
            editor.innerHTML = textarea.value || '';

            const sourceBox = document.createElement('textarea');
            sourceBox.className = 'rte-source hidden';
            sourceBox.value = textarea.value || '';

            let sourceMode = false;

            const controls = [
                { cmd: 'formatBlock', val: 'h2', label: 'H2', title: 'Heading 2' },
                { cmd: 'formatBlock', val: 'h3', label: 'H3', title: 'Heading 3' },
                { cmd: 'formatBlock', val: 'p', label: 'P', title: 'Paragraph' },
                { sep: true },
                { cmd: 'bold', icon: 'fa-bold', title: 'Bold' },
                { cmd: 'italic', icon: 'fa-italic', title: 'Italic' },
                { cmd: 'underline', icon: 'fa-underline', title: 'Underline' },
                { cmd: 'strikeThrough', icon: 'fa-strikethrough', title: 'Strikethrough' },
                { sep: true },
                { cmd: 'insertUnorderedList', icon: 'fa-list-ul', title: 'Bullet list' },
                { cmd: 'insertOrderedList', icon: 'fa-list-ol', title: 'Numbered list' },
                { cmd: 'formatBlock', val: 'blockquote', icon: 'fa-quote-left', title: 'Blockquote' },
                { cmd: 'formatBlock', val: 'pre', icon: 'fa-code', title: 'Code block' },
                { sep: true },
                { custom: 'link', icon: 'fa-link', title: 'Insert link' },
                { custom: 'inlineCode', label: '`<>`', title: 'Inline code' },
                { cmd: 'removeFormat', icon: 'fa-eraser', title: 'Clear formatting' },
                { sep: true },
                { cmd: 'undo', icon: 'fa-rotate-left', title: 'Undo' },
                { cmd: 'redo', icon: 'fa-rotate-right', title: 'Redo' },
                { sep: true },
                { custom: 'source', label: 'HTML', title: 'Toggle HTML source' },
            ];

            function syncToTextarea() {
                textarea.value = sourceMode ? sourceBox.value : editor.innerHTML;
            }

            controls.forEach((ctrl) => {
                if (ctrl.sep) {
                    const sep = document.createElement('span');
                    sep.className = 'rte-sep';
                    toolbar.appendChild(sep);
                    return;
                }
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'rte-btn';
                btn.title = ctrl.title || '';
                if (ctrl.icon) {
                    btn.innerHTML = `<i class="fa-solid ${ctrl.icon}"></i>`;
                } else {
                    btn.textContent = ctrl.label;
                }

                btn.addEventListener('mousedown', (e) => {
                    // Prevent editor blur before command executes
                    e.preventDefault();
                });

                btn.addEventListener('click', () => {
                    if (ctrl.custom === 'source') {
                        sourceMode = !sourceMode;
                        btn.classList.toggle('is-active', sourceMode);
                        if (sourceMode) {
                            sourceBox.value = editor.innerHTML;
                            editor.classList.add('hidden');
                            sourceBox.classList.remove('hidden');
                            sourceBox.focus();
                        } else {
                            editor.innerHTML = sourceBox.value;
                            sourceBox.classList.add('hidden');
                            editor.classList.remove('hidden');
                            editor.focus();
                        }
                        syncToTextarea();
                        return;
                    }
                    if (sourceMode) return;
                    editor.focus();
                    if (ctrl.custom === 'link') {
                        const url = window.prompt('Enter URL (https://...)');
                        if (url) document.execCommand('createLink', false, url.trim());
                    } else if (ctrl.custom === 'inlineCode') {
                        const sel = window.getSelection();
                        const text = sel ? sel.toString() : '';
                        if (text) {
                            document.execCommand('insertHTML', false, `<code>${text.replace(/</g, '&lt;')}</code>`);
                        }
                    } else {
                        document.execCommand(ctrl.cmd, false, ctrl.val || null);
                    }
                    syncToTextarea();
                });

                toolbar.appendChild(btn);
            });

            editor.addEventListener('input', syncToTextarea);
            sourceBox.addEventListener('input', syncToTextarea);
            if (textarea.form) {
                textarea.form.addEventListener('submit', syncToTextarea);
            }

            textarea.style.display = 'none';
            textarea.parentNode.insertBefore(wrapper, textarea);
            wrapper.appendChild(toolbar);
            wrapper.appendChild(editor);
            wrapper.appendChild(sourceBox);
            wrapper.appendChild(textarea);
        });
    }

    // ------------------------------------------------------------------
    // Live Icon Class Preview & Proficiency Slider Sync
    // ------------------------------------------------------------------
    function initFieldEnhancements() {
        document.querySelectorAll('input[data-icon-preview="true"]').forEach((input) => {
            const preview = document.querySelector(`[data-icon-target="${input.id}"]`);
            if (!preview) return;
            const update = () => {
                const cls = input.value.trim();
                preview.className = cls ? cls : 'fa-solid fa-icons';
            };
            update();
            input.addEventListener('input', update);
        });

        document.querySelectorAll('input[data-range-sync="true"]').forEach((numInput) => {
            const range = document.querySelector(`[data-range-for="${numInput.id}"]`);
            const label = document.querySelector(`[data-range-label="${numInput.id}"]`);
            if (!range) return;
            const syncFromRange = () => {
                numInput.value = range.value;
                if (label) label.textContent = `${range.value}%`;
            };
            const syncFromNum = () => {
                const clamped = Math.max(1, Math.min(100, parseInt(numInput.value || '50', 10)));
                range.value = String(clamped);
                if (label) label.textContent = `${clamped}%`;
            };
            syncFromNum();
            range.addEventListener('input', syncFromRange);
            numInput.addEventListener('input', syncFromNum);
        });
    }

    // ------------------------------------------------------------------
    // Inline AJAX Quick-Status Toggles
    // ------------------------------------------------------------------
    function initQuickToggles() {
        const csrf = getCookie('csrftoken');
        document.querySelectorAll('[data-toggle-url]').forEach((btn) => {
            btn.addEventListener('click', async () => {
                const url = btn.dataset.toggleUrl;
                const labelEl = btn.querySelector('[data-toggle-label]');
                btn.classList.add('is-busy');
                try {
                    const res = await fetch(url, {
                        method: 'POST',
                        headers: {
                            'X-CSRFToken': csrf,
                            'X-Requested-With': 'XMLHttpRequest',
                        },
                    });
                    const data = await res.json();
                    if (!res.ok || !data.ok) {
                        showToast(data.error || 'Could not update status.', 'error');
                        return;
                    }
                    btn.dataset.state = String(data.value);
                    btn.setAttribute('aria-pressed', String(data.value));
                    if (labelEl) labelEl.textContent = data.label;
                    showToast(data.message || 'Status updated.', 'success');
                } catch (err) {
                    showToast('Network error while toggling status.', 'error');
                } finally {
                    btn.classList.remove('is-busy');
                }
            });
        });
    }

    // ------------------------------------------------------------------
    // Bulk Selection Bar
    // ------------------------------------------------------------------
    function initBulkActions() {
        const selectAll = document.getElementById('dash-select-all');
        const selectAllProxies = Array.from(document.querySelectorAll('[data-select-all-proxy]'));
        const bulkBar = document.getElementById('dash-bulk-bar');
        const bulkCount = document.getElementById('dash-bulk-count');
        const bulkForm = document.getElementById('dash-bulk-form');
        const clearBtn = document.getElementById('dash-bulk-clear');
        if (!bulkBar || !bulkForm) return;

        const rowChecks = Array.from(document.querySelectorAll('[data-row-check]'));

        function syncBar() {
            const checked = rowChecks.filter((c) => c.checked);
            rowChecks.forEach((c) => {
                const tr = c.closest('tr');
                if (tr) tr.classList.toggle('is-selected', c.checked);
            });
            const allChecked = rowChecks.length > 0 && checked.length === rowChecks.length;
            const partial = checked.length > 0 && checked.length < rowChecks.length;
            [selectAll, ...selectAllProxies].forEach((box) => {
                if (!box) return;
                box.checked = allChecked;
                box.indeterminate = partial;
            });
            if (bulkCount) bulkCount.textContent = String(checked.length);
            bulkBar.classList.toggle('is-visible', checked.length > 0);
        }

        [selectAll, ...selectAllProxies].forEach((box) => {
            if (!box) return;
            box.addEventListener('change', () => {
                rowChecks.forEach((c) => {
                    c.checked = box.checked;
                });
                syncBar();
            });
        });
        rowChecks.forEach((c) => c.addEventListener('change', syncBar));
        if (clearBtn) {
            clearBtn.addEventListener('click', () => {
                rowChecks.forEach((c) => {
                    c.checked = false;
                });
                syncBar();
            });
        }

        bulkForm.querySelectorAll('button[data-bulk-action]').forEach((btn) => {
            btn.addEventListener('click', () => {
                const action = btn.dataset.bulkAction;
                const needConfirm = btn.dataset.bulkConfirm === 'true';
                const checkedIds = rowChecks.filter((c) => c.checked).map((c) => c.value);
                if (!checkedIds.length) return;
                if (needConfirm && !window.confirm(`Delete ${checkedIds.length} selected record(s)? This cannot be undone.`)) {
                    return;
                }
                bulkForm.querySelectorAll('input[name="selected_ids"]').forEach((el) => el.remove());
                checkedIds.forEach((id) => {
                    const hidden = document.createElement('input');
                    hidden.type = 'hidden';
                    hidden.name = 'selected_ids';
                    hidden.value = id;
                    bulkForm.appendChild(hidden);
                });
                bulkForm.querySelector('input[name="action"]').value = action;
                bulkForm.submit();
            });
        });
    }

    // ------------------------------------------------------------------
    // Inline Formsets (e.g. Experience Bullet Points inside Experience)
    // ------------------------------------------------------------------
    function initInlineFormsets() {
        document.querySelectorAll('[data-inline-formset]').forEach((section) => {
            const prefix = section.dataset.prefix;
            const totalInput = section.querySelector(`input[name="${prefix}-TOTAL_FORMS"]`);
            const list = section.querySelector('[data-inline-list]');
            const addBtn = section.querySelector('[data-inline-add]');
            const tpl = section.querySelector('template[data-inline-template]');
            if (!totalInput || !list || !addBtn || !tpl) return;

            function bindDeleteVisual(row) {
                const checkbox = row.querySelector('input[name$="-DELETE"]');
                const removeBtn = row.querySelector('[data-inline-remove]');
                if (!checkbox || !removeBtn) return;

                if (checkbox.checked) {
                    row.style.display = 'none';
                }

                removeBtn.addEventListener('click', () => {
                    const idInput = row.querySelector('input[name$="-id"]');
                    const isExisting = idInput && idInput.value.trim() !== '';

                    // Mark DELETE so Django deletes saved rows and skips unsaved rows safely
                    checkbox.checked = true;
                    row.querySelectorAll('[required]').forEach((el) => el.removeAttribute('required'));

                    if (!isExisting) {
                        row.querySelectorAll('textarea, input[type="text"]').forEach((el) => {
                            el.value = '';
                        });
                    }

                    row.style.transition = 'opacity 0.16s ease, transform 0.16s ease';
                    row.style.opacity = '0';
                    row.style.transform = 'scale(0.98)';
                    setTimeout(() => {
                        row.style.display = 'none';
                    }, 160);
                });
            }

            list.querySelectorAll('[data-inline-row]').forEach(bindDeleteVisual);

            addBtn.addEventListener('click', () => {
                const index = parseInt(totalInput.value, 10) || 0;
                const html = tpl.innerHTML.replace(/__prefix__/g, String(index));
                const holder = document.createElement('div');
                holder.innerHTML = html.trim();
                const row = holder.firstElementChild;
                if (!row) return;
                list.appendChild(row);
                totalInput.value = String(index + 1);
                bindDeleteVisual(row);
                const firstInput = row.querySelector('textarea, input[type="text"]');
                if (firstInput) firstInput.focus();
            });
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        initTheme();
        initSidebar();
        initCommandPalette();
        initAutoSlug();
        initDropzones();
        initRichTextEditors();
        initFieldEnhancements();
        initQuickToggles();
        initBulkActions();
        initInlineFormsets();
    });
})();
