(() => {
    'use strict';

    const matchCards = [...document.querySelectorAll('.match-entry')];
    const queueButtons = [...document.querySelectorAll('.queue-filter')];
    const resultFilter = document.querySelector('#result-filter');
    const searchParams = new URLSearchParams(window.location.search);
    let activeQueue = searchParams.get('queue') || 'all';

    if (!queueButtons.some(button => button.dataset.queue === activeQueue)) {
        activeQueue = 'all';
    }
    if (
        resultFilter &&
        [...resultFilter.options].some(option => option.value === searchParams.get('result'))
    ) {
        resultFilter.value = searchParams.get('result');
    }

    function setStat(name, value) {
        document.querySelectorAll(`[data-stat="${name}"]`).forEach(element => {
            element.textContent = value;
        });
    }

    function updateStatistics(visibleCards) {
        const playerCards = visibleCards.filter(card => card.dataset.hasPlayer === 'true');
        const games = playerCards.length;
        const wins = playerCards.filter(card => card.dataset.result === 'victory').length;
        const losses = playerCards.filter(card => card.dataset.result === 'defeat').length;
        const winRate = wins + losses ? wins / (wins + losses) * 100 : 0;
        const totals = playerCards.reduce((sum, card) => {
            for (const key of ['kills', 'deaths', 'assists']) {
                const value = Number(card.dataset[key]);
                sum[key] += Number.isFinite(value) ? Math.max(value, 0) : 0;
            }

            const duration = Number(card.dataset.duration);
            const cs = Number(card.dataset.cs);
            if (Number.isFinite(duration) && duration > 0 && Number.isFinite(cs) && cs >= 0) {
                sum.duration += duration;
                sum.cs += cs;
            }
            return sum;
        }, { kills: 0, deaths: 0, assists: 0, cs: 0, duration: 0 });
        const average = key => games ? (totals[key] / games).toFixed(1) : '—';
        const averageKda = games
            ? `${average('kills')} / ${average('deaths')} / ${average('assists')}`
            : '—';
        let kdaRatio = '—';
        let csPerMinute = '—';
        if (games) {
            kdaRatio = totals.deaths
                ? `${((totals.kills + totals.assists) / totals.deaths).toFixed(2)}:1 KDA`
                : 'Perfect KDA';
            csPerMinute = totals.duration
                ? (totals.cs / (totals.duration / 60)).toFixed(1)
                : '0.0';
        }

        setStat('games', games);
        setStat('wins', wins);
        setStat('losses', losses);
        setStat('win-rate', games ? `${winRate.toFixed(0)}%` : '—');
        setStat('avg-kills', average('kills'));
        setStat('avg-deaths', average('deaths'));
        setStat('avg-assists', average('assists'));
        setStat('avg-kda', averageKda);
        setStat('kda-ratio', kdaRatio);
        setStat('cs-per-min', csPerMinute);

        document.querySelector('#winrate-ring')?.style.setProperty('--win-rate', `${winRate}%`);
        document.querySelector('#winrate-ring')?.classList.toggle('no-results', wins + losses === 0);
        const sidebarBar = document.querySelector('.sidebar-bar > span');
        if (sidebarBar) {
            sidebarBar.style.width = `${winRate}%`;
        }
        const winRateBar = document.querySelector('#floating-winrate-bar');
        if (winRateBar) {
            winRateBar.style.width = `${winRate}%`;
            winRateBar.parentElement.setAttribute('aria-valuenow', winRate.toFixed(1));
        }
    }

    function updateFilterParams(url, result) {
        if (activeQueue === 'all') {
            url.searchParams.delete('queue');
        } else {
            url.searchParams.set('queue', activeQueue);
        }
        if (result === 'all') {
            url.searchParams.delete('result');
        } else {
            url.searchParams.set('result', result);
        }
    }

    function applyFilters() {
        const result = resultFilter?.value || 'all';
        const visibleCards = [];
        matchCards.forEach(card => {
            const queueExcluded = activeQueue !== 'all' && card.dataset.queue !== activeQueue;
            const resultExcluded = result !== 'all' && card.dataset.result !== result;
            card.hidden = queueExcluded || resultExcluded;
            if (!card.hidden) {
                visibleCards.push(card);
            }
        });
        queueButtons.forEach(button => {
            const selected = button.dataset.queue === activeQueue;
            button.classList.toggle('active', selected);
            button.setAttribute('aria-pressed', String(selected));
        });

        const matchCount = document.querySelector('#match-count');
        if (matchCount) {
            matchCount.textContent = `${visibleCards.length} of ${matchCards.length} loaded matches shown`;
        }
        const emptyState = document.querySelector('#filter-empty');
        if (emptyState) {
            emptyState.hidden = !matchCards.length || visibleCards.length > 0;
        }
        updateStatistics(visibleCards);

        const currentUrl = new URL(window.location.href);
        updateFilterParams(currentUrl, result);
        window.history.replaceState(null, '', currentUrl);
        const loadMoreLink = document.querySelector('#load-more');
        if (loadMoreLink) {
            const nextUrl = new URL(loadMoreLink.href);
            updateFilterParams(nextUrl, result);
            loadMoreLink.href = nextUrl.href;
        }
    }

    queueButtons.forEach(button => {
        button.addEventListener('click', () => {
            activeQueue = button.dataset.queue;
            applyFilters();
        });
    });
    resultFilter?.addEventListener('change', applyFilters);
    document.querySelector('#clear-filters')?.addEventListener('click', () => {
        activeQueue = 'all';
        if (resultFilter) {
            resultFilter.value = 'all';
        }
        applyFilters();
    });

    function setExpanded(card, expanded) {
        const button = card.querySelector('.expand-match');
        const panel = document.getElementById(button.getAttribute('aria-controls'));
        const label = button.getAttribute('aria-label').replace(
            /^(Expand|Collapse)/,
            expanded ? 'Collapse' : 'Expand'
        );
        button.setAttribute('aria-expanded', String(expanded));
        button.setAttribute('aria-label', label);
        panel.hidden = !expanded;
    }

    matchCards.forEach(card => {
        const button = card.querySelector('.expand-match');
        card.querySelector('.match-card').addEventListener('click', event => {
            if (event.target.closest('a') || window.getSelection()?.toString()) {
                return;
            }
            setExpanded(card, button.getAttribute('aria-expanded') !== 'true');
        });
        card.querySelector('.collapse-match')?.addEventListener('click', () => {
            setExpanded(card, false);
            button.focus({ preventScroll: true });
            const bounds = card.getBoundingClientRect();
            if (bounds.top < 0) {
                card.scrollIntoView({ block: 'start' });
            }
        });
    });

    const statsToggle = document.querySelector('#toggle-stats');

    function setStatsMinimized(minimized) {
        document.querySelector('#stats-content').hidden = minimized;
        document.querySelector('#match-stats').classList.toggle('is-minimized', minimized);
        statsToggle.setAttribute('aria-expanded', String(!minimized));
        statsToggle.setAttribute('aria-label', minimized ? 'Expand statistics' : 'Minimize statistics');
        statsToggle.textContent = minimized ? '+' : '−';
    }

    if (statsToggle) {
        try {
            const savedPreference = localStorage.getItem('lemon-stats-minimized')
                ?? localStorage.getItem('riftalytics-stats-minimized');
            setStatsMinimized(savedPreference === 'true');
            if (savedPreference !== null) {
                localStorage.setItem('lemon-stats-minimized', savedPreference);
            }
        } catch (_) { }

        statsToggle.addEventListener('click', () => {
            const minimized = statsToggle.getAttribute('aria-expanded') === 'true';
            setStatsMinimized(minimized);
            try {
                localStorage.setItem('lemon-stats-minimized', String(minimized));
            } catch (_) { }
        });
    }

    document.querySelectorAll('[data-loading-form]').forEach(form => {
        form.addEventListener('submit', () => {
            const button = form.querySelector('button[type="submit"]');
            button.dataset.originalLabel = button.textContent;
            button.disabled = true;
            button.textContent = button.dataset.loadingLabel || 'Loading…';
        });
    });
    window.addEventListener('pageshow', () => {
        document.querySelectorAll('[data-original-label]').forEach(button => {
            button.disabled = false;
            button.textContent = button.dataset.originalLabel;
        });
    });

    const championManifests = new Map();

    function markMissingImage(image) {
        if (!image.closest('.asset')) {
            return;
        }
        image.hidden = true;
        image.parentElement.classList.add('asset-missing');
    }

    async function recoverChampionImage(image) {
        const champion = image.dataset.championName;
        const match = image.src.match(/\/cdn\/([^/]+)\/img\/champion\/[^/]+\.png(?:\?.*)?$/);
        if (!champion || !match || image.dataset.championRetry) {
            markMissingImage(image);
            return;
        }
        image.dataset.championRetry = 'true';
        const patch = match[1];
        let filename = champion === 'FiddleSticks' ? 'Fiddlesticks.png' : '';
        if (!filename) {
            if (!championManifests.has(patch)) {
                championManifests.set(patch, fetch(
                    `https://ddragon.leagueoflegends.com/cdn/${patch}/data/en_US/champion.json`
                ).then(response => response.ok ? response.json() : null).catch(() => null));
            }
            const manifest = await championManifests.get(patch);
            const entry = Object.values(manifest?.data || {}).find(value =>
                value.id?.toLowerCase() === champion.toLowerCase() ||
                value.name?.toLowerCase() === champion.toLowerCase()
            );
            filename = entry?.image?.full || '';
        }
        if (!filename) {
            markMissingImage(image);
            return;
        }
        const replacement = image.src.replace(/\/img\/champion\/[^/]+\.png(?:\?.*)?$/, `/img/champion/${filename}`);
        if (replacement === image.src) {
            markMissingImage(image);
            return;
        }
        image.src = replacement;
    }

    document.addEventListener('error', event => {
        if (event.target instanceof HTMLImageElement) {
            recoverChampionImage(event.target);
        }
    }, true);
    document.querySelectorAll('.asset img').forEach(image => {
        if (image.complete && !image.naturalWidth) {
            recoverChampionImage(image);
        }
    });

    applyFilters();
})();
