// Separate from the ordinary library so switching scope never redirects writes.
globalThis.StellarFederation = {
  bind({ api, token, toast }) {
    const dialog = document.createElement('dialog');
    dialog.id = 'group-search';
    dialog.innerHTML = `<form method="dialog" class="dialog-head"><h2>联合检索</h2><button class="icon-button" aria-label="关闭">×</button></form>
 <div class="group-scroll"><details><summary>管理电脑</summary><div id="group-members"></div>
 <div id="group-inbound"></div><div id="group-secret"></div>
 <form id="group-join"><input aria-label="电脑邀请" placeholder="粘贴来源电脑的 SG1 邀请" required><button>请求只读访问</button></form><div id="group-verify"></div></details>
 <form id="group-query"><input maxlength="200" required placeholder="在本组搜索关键词"><button>搜索</button></form>
 <div id="group-info" role="status"></div><div id="group-output"></div>
 <section id="group-ai" hidden><form><input placeholder="基于勾选的资料提问" maxlength="2000" required><button>联合问答</button></form><div></div></section></div>`;
    document.body.append(dialog);
    const el = (id) => dialog.querySelector(id),
      members = el('#group-members'),
      secret = el('#group-secret'),
      verify = el('#group-verify'),
      form = el('#group-query'),
      out = el('#group-output'),
      ai = el('#group-ai');
    const call = (action, data = {}) => api('/api/federation/' + action, data);
    let state,
      version = 0,
      session = 0,
      timer;
    function add(parent, tag, value = '') {
      const node = document.createElement(tag);
      node.textContent = value;
      parent.append(node);
      return node;
    }
    function button(parent, label, fn) {
      const b = add(parent, 'button', label);
      b.type = 'button';
      b.onclick = async () => {
        b.disabled = true;
        try {
          await fn();
        } catch (e) {
          alert(e.message);
        } finally {
          b.disabled = false;
        }
      };
      return b;
    }
    function clear() {
      version++;
      out.replaceChildren();
      ai.hidden = true;
      ai.querySelector('form').onsubmit = null;
      ai.querySelector('button').disabled = false;
      ai.lastChild.replaceChildren();
      ai.querySelector('input').value = '';
    }
    function render(s) {
      if (!dialog.open) return;
      if (state?.group !== s.group) {
        session++;
        form.reset();
        el('#group-join').reset();
        verify.replaceChildren();
      }
      // Incoming reader approvals do not change our outgoing search scope.
      if (
        state?.group !== s.group ||
        JSON.stringify(state?.peers) !== JSON.stringify(s.peers)
      )
        clear();
      state = s;
      members.replaceChildren();
      secret.replaceChildren();
      el('details').open = !s.group || !s.peers.length;
      el('summary').textContent = s.group
        ? s.name + ' · 管理电脑'
        : '创建或加入检索组';
      el('#group-info').textContent = s.group
        ? '搜索范围 · ' +
          [s.local + '（本机）', ...s.peers.map((p) => p.name)].join('、')
        : '加入组后可搜索组内电脑。普通搜索仍只查本机。';
      form.hidden = !s.group;
      function manage(action, data) {
        return call(action, { group: s.group, ...data }).then(render);
      }
      if (!s.group) {
        const row = add(members, 'div'),
          name = add(row, 'input');
        name.placeholder = '组名，例如家庭';
        name.maxLength = 40;
        button(row, '创建组', () => manage('create', { name: name.value }));
      } else {
        add(
          members,
          'p',
          '每台电脑只属于一个组。授权后对方可检索本机全部在库资料、阅读正文和下载附件。双向访问需分别授权。',
        );
        if (s.enabled)
          button(members, '生成一次性邀请', async () => {
            const data = await call('invite', { group: s.group });
            if (state !== s || !dialog.open) return;
            secret.replaceChildren();
            add(secret, 'p', '在另一台电脑粘贴邀请，5 分钟内有效，请勿公开。');
            const field = add(secret, 'input');
            field.value = data.code;
            field.readOnly = true;
            field.select();
            setTimeout(() => {
              if (field.isConnected) secret.replaceChildren();
            }, 300000);
            button(secret, '复制邀请', async () => {
              field.select();
              await navigator.clipboard.writeText(field.value);
              toast('已复制');
            });
          });
        else
          add(
            members,
            'p',
            '要邀请其他电脑读取本机，请先在设置中开启手机连接。',
          );
        for (const [list, label, action] of [
          [s.peers, '可检索', 'remove'],
          [s.readers, '可读取本机', 'revoke'],
        ]) {
          for (const p of list) {
            const row = add(members, 'div', label + ' · ' + p.name + '  ');
            button(row, action === 'remove' ? '移除' : '撤销授权', () =>
              manage(action, { id: p.id }),
            );
          }
        }
        button(members, '退出组', () => {
          if (confirm('清除本机所有组内连接和读取授权？'))
            return manage('leave', { confirmed: true });
        });
      }
      const incoming = el('#group-inbound');
      incoming.replaceChildren();
      for (const p of s.pending) {
        el('details').open = true;
        secret.replaceChildren();
        const row = add(
          incoming,
          'p',
          p.name + ' 请求读取本机全部资料。核对码 ' + p.code + ' ',
        );
        for (const approve of [true, false])
          button(row, approve ? '一致，允许读取' : '拒绝', () =>
            manage('decide', { id: p.id, approve }),
          );
      }
    }
    el('#group-join').onsubmit = async (e) => {
      e.preventDefault();
      const input = e.target.querySelector('input'),
        opening = session;
      e.submitter.disabled = true;
      try {
        const data = await call('start', { code: input.value.trim() });
        if (session !== opening || !dialog.open) return;
        input.value = '';
        verify.replaceChildren();
        add(
          verify,
          'p',
          '加入「' +
            data.name +
            '」· 请在来源电脑核对 ' +
            data.code +
            ' 并批准',
        );
        button(verify, '已批准，完成配对', async () => {
          const s = await call('finish', { id: data.id });
          verify.replaceChildren();
          render(s);
        });
      } catch (e) {
        if (session === opening && dialog.open) alert(e.message);
      } finally {
        el('#group-join button').disabled = false;
      }
    };
    async function download(ref, file) {
      const r = await fetch('/api/federation/file', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Knowledge-Token': token(),
        },
        body: JSON.stringify({ ...ref, path: file.path }),
      });
      if (!r.ok) throw Error('无法下载，请检查来源电脑连接');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await r.blob());
      a.download = file.name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    }
    form.onsubmit = (e) => {
      e.preventDefault();
      const query = form.querySelector('input').value.trim();
      if (!query) return;
      clear();
      const v = version,
        group = state.group;
      el('details').open = false;
      const selected = new Map();
      ai.querySelector('form').onsubmit = async (e) => {
        e.preventDefault();
        const question = ai.querySelector('input').value.trim(),
          refs = Array.from(selected.values()),
          box = ai.lastChild;
        if (!question || !refs.length || refs.length > 12)
          return alert('请输入问题，并勾选 1 至 12 条在线资料');
        const base = { group, source: 'local' },
          submit = e.submitter;
        submit.disabled = true;
        try {
          const m = await call('model', base);
          if (
            v !== version ||
            !confirm(
              '将问题和以下资料片段发送到 ' +
                m.destination +
                ' ' +
                m.model +
                '？\n' +
                refs.map((r) => r.label).join('\n'),
            )
          )
            return;
          box.textContent = '正在整理答案…';
          const data = await call('ask', {
            ...base,
            query,
            question,
            items: refs,
            confirmed: true,
            fingerprint: m.fingerprint,
          });
          if (v !== version) return;
          box.textContent = data.answer;
          refs.forEach((r, i) =>
            button(box, '[' + (i + 1) + '] ' + r.label, () => r.open()),
          );
        } catch (e) {
          if (v === version) box.textContent = e.message;
        } finally {
          if (version === v) submit.disabled = false;
        }
      };
      for (const peer of [
        { id: 'local', name: state.local + '（本机）' },
        ...state.peers,
      ]) {
        const section = add(out, 'section'),
          head = add(section, 'strong', peer.name + ' · 正在检索…'),
          base = { group, source: peer.id };
        call('search', { ...base, query })
          .then((data) => {
            if (v !== version) return;
            head.textContent =
              peer.name +
              ' · ' +
              data.items.length +
              ' 条' +
              (data.cached
                ? ' · 离线快照 ' + new Date(data.time * 1000).toLocaleString()
                : '');
            for (const hit of data.items) {
              const row = add(section, 'article'),
                ref = {
                  ...base,
                  id: hit.id,
                  label: peer.name + ' · ' + hit.title,
                };
              if (!data.cached) {
                ai.hidden = false;
                const check = add(row, 'input');
                check.type = 'checkbox';
                check.setAttribute('aria-label', '选择 ' + hit.title);
                check.onchange = () =>
                  check.checked
                    ? selected.set(check, ref)
                    : selected.delete(check);
                const title = button(row, hit.title, async () => {
                  if (detail.childNodes.length) {
                    detail.hidden = !detail.hidden;
                    return;
                  }
                  const { item } = await call('detail', ref);
                  add(detail, 'p', item.text || item.summary);
                  for (const f of item.attachments)
                    button(detail, '下载 · ' + f.name, () => download(ref, f));
                });
                ref.open = () => {
                  row.scrollIntoView({ block: 'center' });
                  if (!detail.childNodes.length || detail.hidden) title.click();
                };
              } else add(row, 'b', hit.title);
              add(row, 'p', hit.snippet || hit.summary);
              const detail = add(row, 'div');
            }
          })
          .catch((e) => (head.textContent = peer.name + ' · ' + e.message));
      }
    };
    document.getElementById('group-open').onclick = async () => {
      try {
        const s = await call('status');
        el('h2').textContent=document.getElementById('group-open').textContent;
        dialog.showModal();
        render(s);
        timer = setInterval(async () => {
          const current = state;
          try {
            const next = await call('status');
            if (
              state === current &&
              JSON.stringify(next) !== JSON.stringify(current)
            )
              render(next);
          } catch {}
        }, 3000);
      } catch (e) {
        toast(e.message);
      }
    };
    dialog.onclose = () => {
      clearInterval(timer);
      session++;
      state = null;
      form.reset();
      clear();
      secret.replaceChildren();
      verify.replaceChildren();
      el('#group-join').reset();
    };
  },
};
