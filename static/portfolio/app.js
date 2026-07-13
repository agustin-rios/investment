/**
 * Página de comparación de portafolios: lee /api/portfolios/{id}/ (para asignar
 * un color fijo por activo) y /api/portfolios/{id}/history/ (para V_t y w_i,t),
 * y dibuja los 3 gráficos con Chart.js. Sin dependencias de red: Chart.js está
 * vendoreado en static/vendor/.
 */
(function () {
  'use strict';

  const CONFIG = JSON.parse(document.getElementById('page-config').textContent);
  const TOP_SLOTS = 7; // + 1 slot fijo para "Otros" => 8 series categóricas como máximo.

  const state = {
    a: CONFIG.defaultA,
    b: CONFIG.defaultB,
    start: CONFIG.minDate,
    end: CONFIG.maxDate,
  };

  const charts = { value: null, weightsA: null, weightsB: null };

  // Asigna el color de cada activo UNA sola vez, a partir de todos los portafolios
  // existentes (no solo el par A/B elegido). Así un activo conserva siempre el
  // mismo color aunque el usuario cambie qué portafolios está comparando —
  // "el color sigue a la entidad, nunca al ranking del filtro actual".
  let globalRanking = null;

  // Se incrementa en cada load(); una respuesta que resuelve después de que otro
  // load() ya arrancó se descarta en vez de pisar los gráficos con datos viejos.
  let currentRequestId = 0;

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function formatCurrency(value) {
    return '$' + Number(value).toLocaleString('es-CL', { maximumFractionDigits: 0 });
  }

  function formatPercent(value) {
    return (Number(value) * 100).toFixed(2) + '%';
  }

  async function fetchJSON(url) {
    const response = await fetch(url);
    let data;
    try {
      data = await response.json();
    } catch (parseErr) {
      throw new Error(`Respuesta inesperada del servidor (${response.status}) al consultar ${url}.`);
    }
    if (!response.ok) {
      const detail = data && data.extra && data.extra.fields
        ? Object.entries(data.extra.fields).map(([field, errors]) => `${field}: ${errors.join(' ')}`).join(' | ')
        : '';
      throw new Error([data.message, detail].filter(Boolean).join(' — '));
    }
    return data;
  }

  function setLoading(isLoading) {
    ['value-card', 'weights-a-card', 'weights-b-card'].forEach((id) => {
      const card = document.getElementById(id);
      card.classList.toggle('is-loading', isLoading);
      card.setAttribute('aria-busy', String(isLoading));
    });
  }

  function showError(message) {
    const banner = document.getElementById('error-banner');
    banner.textContent = message;
    banner.style.display = 'block';
  }

  function hideError() {
    const banner = document.getElementById('error-banner');
    banner.style.display = 'none';
    banner.textContent = '';
  }

  function showFatalMessage(message) {
    document.getElementById('filters').style.display = 'none';
    const container = document.querySelector('.charts');
    container.textContent = '';
    const p = document.createElement('p');
    p.className = 'subtitle';
    p.textContent = message;
    container.appendChild(p);
  }

  /**
   * Ranking de activos fijo, calculado una sola vez a partir de TODOS los
   * portafolios (no solo el par A/B elegido) y de su initial_weight (no del
   * rango de fechas elegido). Las top 7 (TOP_SLOTS) reciben un color categórico
   * fijo; el resto se agrupa en un bucket "Otros" identificado por posición
   * (isOther), nunca por coincidencia de nombre con un activo real.
   */
  async function computeGlobalRanking() {
    const details = await Promise.all(CONFIG.portfolios.map((p) => fetchJSON(`/api/portfolios/${p.id}/`)));

    const bestWeight = new Map();
    details.forEach((detail) => {
      detail.assets.forEach((asset) => {
        const weight = Number(asset.initial_weight);
        const previous = bestWeight.get(asset.name) || 0;
        if (weight > previous) bestWeight.set(asset.name, weight);
      });
    });

    // Empate estable por nombre: el orden de portfolio_asset_list() en el backend
    // no tiene order_by propio, así que sin este desempate el ranking podría no
    // ser determinista entre requests.
    const sorted = [...bestWeight.entries()].sort((x, y) => y[1] - x[1] || x[0].localeCompare(y[0]));
    const topNames = sorted.slice(0, TOP_SLOTS).map(([name]) => name);
    const hasOther = sorted.length > topNames.length;

    return {
      topNames,
      hasOther,
      colorVarFor(descriptor) {
        if (descriptor.isOther) return '--series-other';
        const index = topNames.indexOf(descriptor.name);
        return index >= 0 ? `--series-${index + 1}` : '--series-other';
      },
    };
  }

  function seriesDescriptorsFor(ranking) {
    const descriptors = ranking.topNames.map((name) => ({ name, isOther: false }));
    if (ranking.hasOther) descriptors.push({ name: 'Otros', isOther: true });
    return descriptors;
  }

  function weightSeriesFor(history, ranking, descriptor) {
    if (descriptor.isOther) {
      return history.map((row) => {
        let sum = 0;
        Object.keys(row.asset_weights).forEach((assetName) => {
          if (!ranking.topNames.includes(assetName)) sum += Number(row.asset_weights[assetName]);
        });
        return sum;
      });
    }
    return history.map((row) => Number(row.asset_weights[descriptor.name] || 0));
  }

  function buildTable(containerId, caption, headers, rows) {
    const container = document.getElementById(containerId);
    container.textContent = '';

    const table = document.createElement('table');
    table.className = 'data-table';

    // Caption visualmente oculto (la prosa de chart-caption ya lo dice para
    // usuarios videntes) pero necesario para que un lector de pantalla anuncie
    // de qué tabla se trata al entrar en ella.
    const captionEl = document.createElement('caption');
    captionEl.className = 'sr-only';
    captionEl.textContent = caption;
    table.appendChild(captionEl);

    const thead = document.createElement('thead');
    const headRow = document.createElement('tr');
    headers.forEach((text) => {
      const th = document.createElement('th');
      th.scope = 'col';
      th.textContent = text;
      headRow.appendChild(th);
    });
    thead.appendChild(headRow);
    table.appendChild(thead);

    const tbody = document.createElement('tbody');
    rows.forEach((cells) => {
      const tr = document.createElement('tr');
      cells.forEach((text) => {
        const td = document.createElement('td');
        td.textContent = text;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    container.appendChild(table);
  }

  // Hairline vertical que sigue al punto activo — el "crosshair" de interaction.md.
  const crosshairPlugin = {
    id: 'crosshair',
    afterDatasetsDraw(chart) {
      const active = chart.getActiveElements();
      if (!active.length) return;
      const { ctx, chartArea } = chart;
      const x = active[0].element.x;
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(x, chartArea.top);
      ctx.lineTo(x, chartArea.bottom);
      ctx.lineWidth = 1;
      ctx.strokeStyle = cssVar('--baseline');
      ctx.stroke();
      ctx.restore();
    },
  };
  Chart.register(crosshairPlugin);

  function sharedScales(yTickFormatter) {
    return {
      x: {
        grid: { color: cssVar('--gridline'), tickColor: cssVar('--gridline') },
        ticks: { color: cssVar('--text-muted'), maxTicksLimit: 8, autoSkip: true },
      },
      y: {
        grid: { color: cssVar('--gridline'), tickColor: cssVar('--gridline') },
        ticks: { color: cssVar('--text-muted'), callback: yTickFormatter },
      },
    };
  }

  // "Line keys, not boxes" + "values lead, labels follow" (interaction.md): el
  // tooltip usa una línea delgada como key (no un cuadrado) y antepone el valor
  // al nombre de la serie.
  function tooltipStyle(formatValue) {
    return {
      boxWidth: 20,
      boxHeight: 2,
      callbacks: {
        label: (ctx) => `${formatValue(ctx.parsed.y)} — ${ctx.dataset.label}`,
      },
    };
  }

  function renderValueChart(detailA, detailB, historyA, historyB) {
    const labels = historyA.map((row) => row.date);
    const datasets = [
      {
        label: detailA.name,
        data: historyA.map((row) => Number(row.total_value)),
        borderColor: cssVar('--series-1'),
        backgroundColor: cssVar('--series-1'),
        borderWidth: 2,
        pointRadius: 0,
        pointHoverRadius: 5,
        pointHitRadius: 12,
        fill: false,
        tension: 0,
      },
      {
        label: detailB.name,
        data: historyB.map((row) => Number(row.total_value)),
        borderColor: cssVar('--series-2'),
        backgroundColor: cssVar('--series-2'),
        borderWidth: 2,
        pointRadius: 0,
        pointHoverRadius: 5,
        pointHitRadius: 12,
        fill: false,
        tension: 0,
      },
    ];

    const options = {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: 'index', intersect: false },
      scales: sharedScales((value) => formatCurrency(value)),
      plugins: {
        legend: { position: 'bottom', labels: { color: cssVar('--text-secondary'), boxWidth: 20, boxHeight: 2 } },
        tooltip: tooltipStyle(formatCurrency),
      },
    };

    if (charts.value) {
      charts.value.data.labels = labels;
      charts.value.data.datasets = datasets;
      charts.value.options = options;
      charts.value.update();
    } else {
      charts.value = new Chart(document.getElementById('value-chart'), { type: 'line', data: { labels, datasets }, options });
    }

    document.getElementById('value-chart').setAttribute(
      'aria-label',
      `Gráfico de línea: valor total de ${detailA.name} y ${detailB.name} entre ${labels[0]} y ${labels[labels.length - 1]}`,
    );

    buildTable(
      'value-table',
      `Valor total del portafolio: ${detailA.name} vs ${detailB.name}`,
      ['Fecha', detailA.name, detailB.name],
      historyA.map((row, i) => [row.date, formatCurrency(row.total_value), formatCurrency(historyB[i].total_value)]),
    );
  }

  function renderWeightsChart(which, detail, history, ranking) {
    const canvasId = `weights-${which}-chart`;
    const titleId = `weights-${which}-title`;
    document.getElementById(titleId).textContent = `Ponderación por activo — ${detail.name}`;

    const labels = history.map((row) => row.date);
    const descriptors = seriesDescriptorsFor(ranking);
    const datasets = descriptors.map((descriptor) => ({
      label: descriptor.name,
      data: weightSeriesFor(history, ranking, descriptor),
      backgroundColor: cssVar(ranking.colorVarFor(descriptor)),
      borderColor: cssVar('--surface-1'),
      borderWidth: 1.5,
      pointRadius: 0,
      fill: true,
      tension: 0,
    }));

    const options = {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: {
          grid: { color: cssVar('--gridline'), tickColor: cssVar('--gridline') },
          ticks: { color: cssVar('--text-muted'), maxTicksLimit: 8, autoSkip: true },
        },
        y: {
          grid: { color: cssVar('--gridline'), tickColor: cssVar('--gridline') },
          stacked: true,
          min: 0,
          max: 1,
          ticks: { color: cssVar('--text-muted'), callback: (value) => Math.round(value * 100) + '%' },
        },
      },
      plugins: {
        legend: { position: 'bottom', labels: { color: cssVar('--text-secondary'), boxWidth: 12, boxHeight: 12 } },
        tooltip: tooltipStyle(formatPercent),
      },
    };

    const existing = which === 'a' ? charts.weightsA : charts.weightsB;
    if (existing) {
      existing.data.labels = labels;
      existing.data.datasets = datasets;
      existing.options = options;
      existing.update();
    } else {
      const chart = new Chart(document.getElementById(canvasId), { type: 'line', data: { labels, datasets }, options });
      if (which === 'a') charts.weightsA = chart; else charts.weightsB = chart;
    }

    document.getElementById(canvasId).setAttribute(
      'aria-label',
      `Gráfico de área apilada: ponderación por activo de ${detail.name} entre ${labels[0]} y ${labels[labels.length - 1]}`,
    );

    buildTable(
      `weights-${which}-table`,
      `Ponderación por activo: ${detail.name}`,
      ['Fecha', ...descriptors.map((d) => d.name)],
      history.map((row, i) => [row.date, ...descriptors.map((d, idx) => formatPercent(datasets[idx].data[i]))]),
    );
  }

  async function load() {
    const requestId = ++currentRequestId;
    setLoading(true);
    hideError();
    try {
      const [detailA, detailB, historyA, historyB] = await Promise.all([
        fetchJSON(`/api/portfolios/${state.a}/`),
        fetchJSON(`/api/portfolios/${state.b}/`),
        fetchJSON(`/api/portfolios/${state.a}/history/?start_date=${state.start}&end_date=${state.end}`),
        fetchJSON(`/api/portfolios/${state.b}/history/?start_date=${state.start}&end_date=${state.end}`),
      ]);

      // Una petición más lenta puede resolver después de que el usuario ya
      // disparó otra (cambió el portafolio, la fecha, o el tema del SO): si ya
      // no somos la última, no pisamos los gráficos con datos obsoletos.
      if (requestId !== currentRequestId) return;

      renderValueChart(detailA, detailB, historyA, historyB);
      renderWeightsChart('a', detailA, historyA, globalRanking);
      renderWeightsChart('b', detailB, historyB, globalRanking);
    } catch (err) {
      if (requestId !== currentRequestId) return;
      showError(err.message || 'No se pudo cargar la información.');
    } finally {
      if (requestId === currentRequestId) setLoading(false);
    }
  }

  function isoDate(date) {
    return date.toISOString().slice(0, 10);
  }

  function parseIsoDate(str) {
    return new Date(`${str}T00:00:00Z`);
  }

  function applyPreset(preset) {
    const max = parseIsoDate(CONFIG.maxDate);
    const min = parseIsoDate(CONFIG.minDate);
    let start = min;
    if (preset === 'quarter') {
      start = new Date(Math.max(min.getTime(), max.getTime() - 90 * 86400000));
    } else if (preset === 'month') {
      start = new Date(Math.max(min.getTime(), max.getTime() - 30 * 86400000));
    }
    state.start = isoDate(start);
    state.end = CONFIG.maxDate;
    document.getElementById('start-date').value = state.start;
    document.getElementById('end-date').value = state.end;

    document.querySelectorAll('.presets button').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.preset === preset);
    });
    load();
  }

  function clearActivePreset() {
    document.querySelectorAll('.presets button').forEach((btn) => btn.classList.remove('is-active'));
  }

  function populateSelect(select, portfolios, selectedId) {
    select.textContent = '';
    portfolios.forEach((portfolio) => {
      const option = document.createElement('option');
      option.value = portfolio.id;
      option.textContent = portfolio.name;
      if (String(portfolio.id) === String(selectedId)) option.selected = true;
      select.appendChild(option);
    });
  }

  function wireTableToggle(btn) {
    // El sufijo ("valor total del portafolio", etc.) se fija una sola vez a partir
    // del aria-label estático del template; solo el verbo (Ver/Ocultar) cambia.
    const suffix = btn.getAttribute('aria-label').replace(/^(Ver|Ocultar) tabla de datos:\s*/, '');
    btn.addEventListener('click', () => {
      const target = document.getElementById(btn.dataset.target);
      const isVisible = target.classList.toggle('is-visible');
      btn.setAttribute('aria-expanded', String(isVisible));
      const verb = isVisible ? 'Ocultar' : 'Ver';
      btn.textContent = `${verb} tabla`;
      btn.setAttribute('aria-label', `${verb} tabla de datos: ${suffix}`);
    });
  }

  async function init() {
    if (!Array.isArray(CONFIG.portfolios) || CONFIG.portfolios.length < 2) {
      showFatalMessage('Se necesitan al menos 2 portafolios cargados para poder compararlos. Corré "python manage.py seed" y volvé a cargar la página.');
      return;
    }
    if (!CONFIG.minDate || !CONFIG.maxDate) {
      showFatalMessage('Todavía no hay precios cargados. Corré "python manage.py seed" y volvé a cargar la página.');
      return;
    }

    const selectA = document.getElementById('portfolio-a');
    const selectB = document.getElementById('portfolio-b');
    populateSelect(selectA, CONFIG.portfolios, CONFIG.defaultA);
    populateSelect(selectB, CONFIG.portfolios, CONFIG.defaultB);

    const startInput = document.getElementById('start-date');
    const endInput = document.getElementById('end-date');
    [startInput, endInput].forEach((input) => {
      input.min = CONFIG.minDate;
      input.max = CONFIG.maxDate;
    });
    startInput.value = state.start;
    endInput.value = state.end;
    document.querySelector('.presets button[data-preset="all"]').classList.add('is-active');

    selectA.addEventListener('change', () => { state.a = selectA.value; load(); });
    selectB.addEventListener('change', () => { state.b = selectB.value; load(); });
    startInput.addEventListener('change', () => { state.start = startInput.value; clearActivePreset(); load(); });
    endInput.addEventListener('change', () => { state.end = endInput.value; clearActivePreset(); load(); });

    document.querySelectorAll('.presets button').forEach((btn) => {
      btn.addEventListener('click', () => applyPreset(btn.dataset.preset));
    });

    document.querySelectorAll('.table-toggle').forEach(wireTableToggle);

    // Recolorea los gráficos si el usuario cambia el tema del SO en vivo.
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', load);

    try {
      globalRanking = await computeGlobalRanking();
    } catch (err) {
      showError(err.message || 'No se pudo calcular el ranking de activos.');
      return;
    }
    load();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
