/* Socket Chess — frontend. Talks to app.py over Socket.IO; the server owns
 * all chess rules, this file only renders state and captures clicks. */
(function () {
  'use strict';

  const GLYPH = { k: '♚', q: '♛', r: '♜', b: '♝', n: '♞', p: '♟' };
  const VALUE = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
  const FILES = 'abcdefgh';
  const RESULT_TEXT = {
    '1-0': 'White wins', '0-1': 'Black wins', '1/2-1/2': 'Draw',
  };
  const REASON_TEXT = {
    checkmate: 'by checkmate', resignation: 'by resignation',
    stalemate: 'stalemate', insufficientmaterial: 'insufficient material',
    seventymoverule: '75-move rule', fivefoldrepetition: 'repetition',
    repetition: 'repetition',
  };

  const socket = io();
  const $ = (sel) => document.querySelector(sel);
  const store = {
    save: (d) => localStorage.setItem('socket-chess', JSON.stringify(d)),
    load: () => { try { return JSON.parse(localStorage.getItem('socket-chess')); } catch { return null; } },
    clear: () => localStorage.removeItem('socket-chess'),
  };

  let my = { seat: null, code: null, token: null };
  let state = null;
  let selected = null;   // square name of the piece we picked
  let resumeTried = false;

  // ------------------------------------------------------------ socket wiring

  socket.on('connect', () => {
    const saved = store.load();
    if (!resumeTried && saved && saved.token) {
      resumeTried = true;
      socket.emit('join', { mode: 'resume', code: saved.code, token: saved.token, name: playerName() });
    }
  });

  socket.on('joined', (data) => {
    my = { seat: data.seat, code: data.code, token: data.token };
    if (data.token) store.save({ code: data.code, token: data.token });
    render(data.state);
    if (my.seat) { hideOverlay(); }
    else { showOverlay('menu'); toast('Both seats are taken — spectating.'); }
  });

  socket.on('state', (s) => {
    if (selected && (s.turn !== my.seat || s.status.game_over ||
                     !(s.legal || {})[selected])) selected = null;
    state = s;
    render(s);
    const overlay = $('#overlay');
    if (!overlay.hidden && my.seat &&
        (s.players.white.online && s.players.black.online)) hideOverlay();
  });

  socket.on('notice', (d) => toast(d.message));
  socket.on('seat', (d) => { my.seat = d.seat; if (state) render(state); });
  socket.on('error', (d) => {
    toast(d.message, true);
    if (!state) showOverlay('menu');   // failed resume → back to lobby
  });
  socket.on('left', () => {
    store.clear();
    my = { seat: null, code: null, token: null };
    state = null;
    showOverlay('menu');
  });

  // ------------------------------------------------------------------ lobby

  const playerName = () => ($('#name').value.trim() || 'Guest');

  $('#btn-create').onclick = () => {
    socket.emit('join', { mode: 'create', name: playerName() });
    showOverlay('share');
  };
  $('#btn-join').onclick = () => {
    const code = $('#code').value.trim().toUpperCase();
    if (code.length !== 4) return toast('Enter the 4-letter game code.', true);
    socket.emit('join', { mode: 'join', code, name: playerName() });
  };
  $('#code').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('#btn-join').click(); });
  $('#btn-copy').onclick = async () => {
    const link = `${location.origin}/?join=${my.code || ''}`;
    try { await navigator.clipboard.writeText(link); toast('Invite link copied.'); }
    catch { prompt('Copy this link:', link); }
  };

  function showOverlay(section) {
    $('#overlay').hidden = false;
    $('#menu').hidden = section !== 'menu';
    $('#share').hidden = section !== 'share';
  }
  function hideOverlay() { $('#overlay').hidden = true; }

  const prefill = new URLSearchParams(location.search).get('join');
  if (prefill) $('#code').value = prefill.toUpperCase().slice(0, 4);

  // ----------------------------------------------------------------- render

  function fenMap(fen) {
    const map = {};
    fen.split(' ')[0].split('/').forEach((row, i) => {
      let file = 0;
      for (const ch of row) {
        if (/\d/.test(ch)) file += +ch;
        else { map[FILES[file] + (8 - i)] = ch; file += 1; }
      }
    });
    return map;
  }

  function legalTargets() {
    // {from: {to: bestUci}} — promotions collapse to one target (queen).
    const out = {};
    for (const [from, ucis] of Object.entries(state.legal)) {
      out[from] = {};
      for (const u of ucis) {
        const to = u.slice(2, 4);
        if (!out[from][to] || u[4] === 'q') out[from][to] = u;
      }
    }
    return out;
  }

  function render(s) {
    $('#game').hidden = false;
    $('#room-label').textContent = '♞ ' + s.code;
    $('#room-code').textContent = s.code;
    renderBoard(s);
    renderSidebar(s);
  }

  function renderBoard(s) {
    const flipped = my.seat === 'black';
    const pieces = fenMap(s.fen);
    const board = $('#board');
    board.innerHTML = '';

    let targets = {};
    if (selected && my.seat === s.turn && !s.status.game_over) {
      targets = (legalTargets()[selected] || {});
    }

    const kingSq = (() => {
      if (!s.status.check) return null;
      const king = s.turn === 'white' ? 'K' : 'k';
      return Object.keys(pieces).find((sq) => pieces[sq] === king) || null;
    })();

    for (let i = 0; i < 64; i++) {
      const dispRow = Math.floor(i / 8), dispCol = i % 8;
      const row = flipped ? 7 - dispRow : dispRow;
      const col = flipped ? 7 - dispCol : dispCol;
      const sq = FILES[col] + (8 - row);

      const el = document.createElement('div');
      el.className = 'sq ' + ((row + col) % 2 ? 'dark' : 'light');
      el.dataset.sq = sq;

      const piece = pieces[sq];
      if (piece) {
        const p = document.createElement('span');
        p.className = 'piece ' + (piece === piece.toUpperCase() ? 'w' : 'b');
        p.textContent = GLYPH[piece.toLowerCase()];
        el.appendChild(p);
      }
      if (s.last && (sq === s.last.from || sq === s.last.to)) el.classList.add('last');
      if (sq === selected) el.classList.add('sel');
      if (targets[sq]) el.classList.add(piece ? 'cap' : 'move');
      if (sq === kingSq) el.classList.add('check');

      el.onclick = () => clickSquare(sq, pieces, s);
      board.appendChild(el);
    }

    for (let i = 0; i < 8; i++) {
      $('#files').children[i].textContent = FILES[flipped ? 7 - i : i];
      $('#ranks').children[i].textContent = flipped ? i + 1 : 8 - i;
    }
  }

  function clickSquare(sq, pieces, s) {
    if (!my.seat || s.status.game_over || s.turn !== my.seat) return;
    const mine = (p) => p && (my.seat === 'white' ? p === p.toUpperCase() : p === p.toLowerCase());
    const targets = selected ? (legalTargets()[selected] || {}) : {};

    if (selected && targets[sq]) {           // complete the move
      socket.emit('move', { uci: targets[sq] });
      selected = null;
      return;
    }
    selected = mine(pieces[sq]) && sq !== selected ? sq : null;
    renderBoard(s);
  }

  function renderSidebar(s) {
    // status line
    let text;
    if (s.status.game_over) {
      const res = RESULT_TEXT[s.status.result] || 'Game over';
      const why = REASON_TEXT[s.status.reason];
      text = res + (why ? ' — ' + why : '');
    } else {
      text = (s.turn === 'white' ? 'White' : 'Black') + ' to move' +
             (s.status.check ? ' — Check!' : '');
      if (!s.players.white.online || !s.players.black.online) text += ' · waiting for players…';
    }
    $('#status').textContent = text;
    $('#status').className = s.status.game_over ? 'over' : (s.status.check ? 'check' : '');
    $('#spectators').textContent = s.spectators ? `👁 ${s.spectators} watching` : '';

    // players + captured
    for (const seat of ['white', 'black']) {
      const card = $('#p-' + seat);
      card.querySelector('b').textContent =
        `${s.players[seat].name}${my.seat === seat ? ' (you)' : ''}`;
      card.classList.toggle('online', s.players[seat].online);
      card.classList.toggle('turn', !s.status.game_over && s.turn === seat);
      const caps = s.captured[seat].slice()
        .sort((a, b) => VALUE[b.t] - VALUE[a.t])
        .map((p) => `<span class="cp ${p.c}">${GLYPH[p.t]}</span>`).join('');
      card.querySelector('.caps').innerHTML = caps;
    }

    // move list
    const tbody = $('#moves tbody');
    tbody.innerHTML = '';
    for (let i = 0; i < s.moves.length; i += 2) {
      const tr = document.createElement('tr');
      tr.innerHTML = `<td class="no">${i / 2 + 1}.</td><td>${s.moves[i]}</td><td>${s.moves[i + 1] || ''}</td>`;
      tbody.appendChild(tr);
    }
    if (s.moves.length) tbody.lastElementChild.scrollIntoView({ block: 'nearest' });
    $('#moves-card').scrollTop = 1e9;

    // controls
    const isPlayer = Boolean(my.seat);
    $('#btn-resign').hidden = !isPlayer || s.status.game_over;
    $('#btn-rematch').hidden = !isPlayer || !s.status.game_over;
  }

  // --------------------------------------------------------------- controls

  $('#btn-resign').onclick = () => {
    if (confirm('Resign this game?')) socket.emit('resign');
  };
  $('#btn-rematch').onclick = () => socket.emit('rematch');
  $('#btn-leave').onclick = () => socket.emit('leave');

  // ------------------------------------------------------------------ toast

  let toastTimer = null;

  function toast(msg, isError) {
    const el = $('#toast');
    el.textContent = msg;
    el.className = 'show' + (isError ? ' err' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = ''; }, 3200);
  }
})();
