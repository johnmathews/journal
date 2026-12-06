// Live Writing Consistency tiles for the mockup. Draws each .hm-tile from its data-option
// (a | b | c) and the page's selected range, at the tile's own measured width, the way
// CalendarHeatmap.vue would. Pure DOM, no dependencies.
(() => {
  const TODAY = new Date(2026, 11, 6) // Sun 6 Dec 2026, the frozen "today"
  const DAY_LABEL_W = 32 // the app's day-of-week label column
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
  const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
    'September', 'October', 'November', 'December']

  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x }
  const monday = (d) => { const x = new Date(d); const js = x.getDay(); x.setDate(x.getDate() - (js === 0 ? 6 : js - 1)); return x }

  // Deterministic "plausible diary" data: a seeded PRNG, so every tile draws the same days.
  function seeded(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32) }
  function makeDays(first, writeChance, seed) {
    const rnd = seeded(seed)
    const days = new Map()
    for (let d = new Date(first); d <= TODAY; d = addDays(d, 1)) {
      // Quiet spells: a few stretches of a week or two with nothing written.
      if (rnd() < writeChance) days.set(iso(d), Math.round(80 + rnd() ** 1.6 * 900))
    }
    return days
  }
  const DATASETS = {
    pepys: { first: new Date(2026, 0, 1), days: makeDays(new Date(2026, 0, 1), 0.82, 7) },
    long: { first: new Date(2024, 0, 8), days: makeDays(new Date(2024, 0, 8), 0.55, 11) },
  }

  // The selected scenario: which range, and whose entries.
  const SCENARIOS = {
    year: { data: 'pepys', from: new Date(2025, 11, 6), label: 'last-year' },
    'all-pepys': { data: 'pepys', from: null, label: 'all' },
    'all-long': { data: 'long', from: null, label: 'all' },
  }
  let scenario = 'year'

  function rangeStart(sc) { return sc.from ?? DATASETS[sc.data].first }

  function monthsBetween(a, b) { return Math.max(1, Math.round((b - a) / (30.44 * 864e5))) }

  // The subtitle each option writes. A and B name the range they draw; C names what fits.
  function subtitle(option, sc, shownFrom) {
    const first = DATASETS[sc.data].first
    const whole = sc.label === 'all'
      ? `since ${MONTHS_LONG[first.getMonth()]} ${first.getFullYear()}`
      : 'over the last 12 months'
    if (option !== 'c') return `Daily word count ${whole}.`
    const shownMonths = monthsBetween(shownFrom, TODAY)
    const startFits = shownFrom <= rangeStart(sc)
    if (startFits) return `Daily word count ${whole}.`
    const of = sc.label === 'all' ? `all of it, ${whole}` : 'all 12'
    return `Daily word count over the last ${shownMonths} months. The tile is too narrow for ${of}.`
  }

  function quantiles(values) {
    const v = values.filter((x) => x > 0).sort((a, b) => a - b)
    if (!v.length) return [1, 2, 3]
    const p = (q) => v[Math.min(Math.floor(q * v.length), v.length - 1)]
    return [p(0.25), p(0.5), p(0.75)]
  }
  function bucket(words, q) {
    if (!words) return 'hm-0'
    if (words <= q[0]) return 'hm-1'
    if (words <= q[1]) return 'hm-2'
    if (words <= q[2]) return 'hm-3'
    return 'hm-4'
  }

  function draw(tile) {
    const option = tile.dataset.option
    const sc = SCENARIOS[scenario]
    const data = DATASETS[sc.data]
    const body = tile.querySelector('.hm-body')
    const width = body.clientWidth
    const avail = width - DAY_LABEL_W
    const lastMon = monday(TODAY)
    const rangeFirstMon = monday(rangeStart(sc))
    const rangeWeeks = Math.round((lastMon - rangeFirstMon) / (7 * 864e5)) + 1

    let cell = 18
    let gap = 3
    let weeks = rangeWeeks
    if (option === 'b') {
      // Shrink to fit: as large as fits, never above 18 or below 10. Below 10, scroll.
      const col = avail / rangeWeeks
      gap = col >= 15 ? 3 : 2
      cell = Math.max(10, Math.min(18, Math.floor(col) - gap))
    } else if (option === 'c') {
      weeks = Math.min(rangeWeeks, Math.floor(avail / (cell + gap)))
    }
    const firstMon = addDays(lastMon, -7 * (weeks - 1))
    const shownFrom = option === 'c' ? firstMon : rangeStart(sc)
    const colW = cell + gap

    tile.querySelector('.hm-sub').textContent = subtitle(option, sc, shownFrom)

    // Cells, newest week last. Days before the range start or after today are blank.
    const start = option === 'c' ? firstMon : rangeStart(sc)
    const q = quantiles([...data.days].filter(([d]) => d >= iso(start)).map(([, w]) => w))
    const cols = []
    const months = []
    let lastMonth = -1
    for (let w = 0; w < weeks; w++) {
      const col = []
      for (let dow = 0; dow < 7; dow++) {
        const d = addDays(firstMon, w * 7 + dow)
        if (d < start || d > TODAY) { col.push('<i class="hm-cell hm-none"></i>'); continue }
        if (d.getMonth() !== lastMonth) {
          months.push({ w, label: MONTHS[d.getMonth()] + (d.getMonth() === 0 ? ` ${String(d.getFullYear()).slice(2)}` : '') })
          lastMonth = d.getMonth()
        }
        const words = data.days.get(iso(d)) || 0
        col.push(`<i class="hm-cell ${bucket(words, q)}" title="${iso(d)}: ${words} words"></i>`)
      }
      cols.push(`<div class="hm-col">${col.join('')}</div>`)
    }
    // Month labels need about 24px; drop one that would crowd the previous label.
    let lastLeft = -99
    const monthHtml = months.map((m) => {
      const left = m.w * colW
      if (left - lastLeft < 26) return ''
      lastLeft = left
      return `<span style="left:${left}px">${m.label}</span>`
    }).join('')

    const dayLabels = ['Mon', '', 'Wed', '', 'Fri', '', 'Sun']
      .map((l) => `<span style="height:${cell}px">${l}</span>`).join('')

    body.innerHTML = `
      <div class="hm-frame" style="--cell:${cell}px;--gap:${gap}px">
        <div class="hm-days">${dayLabels}</div>
        <div class="hm-scroll" tabindex="0" aria-label="Writing Consistency grid">
          <div class="hm-inner" style="width:${weeks * colW - gap}px">
            <div class="hm-months">${monthHtml}</div>
            <div class="hm-grid">${cols.join('')}</div>
          </div>
        </div>
      </div>
      <div class="hm-legend"><span>Fewer words</span>
        <i class="hm-cell hm-0"></i><i class="hm-cell hm-1"></i><i class="hm-cell hm-2"></i>
        <i class="hm-cell hm-3"></i><i class="hm-cell hm-4"></i><span>More words</span></div>`
    const scroller = body.querySelector('.hm-scroll')
    // Open at the newest week.
    scroller.scrollLeft = scroller.scrollWidth
    const scrolls = scroller.scrollWidth > scroller.clientWidth + 1
    tile.classList.toggle('hm-scrolls', scrolls)
    // A fade on the edge that has more weeks beyond it: macOS hides scrollbars.
    const edge = () => tile.classList.toggle('hm-more-left', scroller.scrollLeft > 2)
    scroller.addEventListener('scroll', edge, { passive: true })
    edge()
    const note = tile.closest('figure')?.querySelector('.hm-fact')
    if (note) {
      note.textContent = `${weeks} weeks drawn, ${cell}px cells, ${scrolls ? 'scrolls' : 'fits'}`
    }
  }

  function drawAll() { document.querySelectorAll('.hm-tile').forEach(draw) }

  document.querySelectorAll('[data-scenario]').forEach((btn) => {
    btn.addEventListener('click', () => {
      scenario = btn.dataset.scenario
      document.querySelectorAll('[data-scenario]').forEach((b) => b.setAttribute('aria-pressed', String(b === btn)))
      drawAll()
    })
  })
  new ResizeObserver(drawAll).observe(document.body)
  drawAll()
})()
