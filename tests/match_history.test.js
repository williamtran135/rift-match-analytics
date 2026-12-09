async function runMatchesTests(source) {
    const assert = (condition, message) => {
        if (!condition) throw new Error(message);
    };
    const settle = async () => {
        for (let index = 0; index < 12; index += 1) await Promise.resolve();
    };
    class Element {
        constructor(dataset = {}) {
            this.dataset = dataset;
            this.hidden = false;
            this.disabled = false;
            this.textContent = '';
            this.attributes = {};
            this.events = {};
            this.children = {};
            this.classList = { toggle() {}, add() {} };
            this.style = { setProperty() {} };
            this.top = 10;
        }
        querySelector(selector) { return this.children[selector] || null; }
        querySelectorAll(selector) { return this.children[selector] || []; }
        addEventListener(type, handler) { this.events[type] = handler; }
        setAttribute(name, value) { this.attributes[name] = value; }
        getAttribute(name) { return this.attributes[name]; }
        getBoundingClientRect() { return { top: this.top, bottom: this.top + 100 }; }
    }
    function card(id, overrides = {}) {
        const entry = new Element({
            ranksUrl: `/matches/NA1_${id}/ranks`, ranksNeeded: 'true', ranksRetryAfter: '0',
            rankQueue: 'Ranked Solo/Duo', rankIconBase: '/static/rank_icons/', mainPuuid: 'player-1', queue: '420', hasPlayer: 'true', result: 'victory',
            kills: '8', deaths: '2', assists: '10', cs: '180', duration: '1800', ...overrides,
        });
        for (const selector of [
            '[data-rank-retry]', '[data-rank-status]', '[data-average-rank]', '[data-average-rank-icon]',
            '[data-rank-summary]', '[data-rank-context]',
            '.expand-match', '.match-card',
        ]) entry.children[selector] = new Element();
        entry.children['.expand-match'].setAttribute('aria-controls', `match-details-${id}`);
        entry.children['.expand-match'].setAttribute('aria-label', 'Expand match details');
        entry.children['[data-average-rank]'].textContent = 'Cached average';
        const player = new Element({ playerRank: 'player-1' });
        player.textContent = 'Cached player';
        player.parentElement = new Element();
        player.parentElement.children['[data-player-rank-icon]'] = new Element();
        entry.children['[data-player-rank]'] = [player];
        return entry;
    }
    function browser(cards, search = '', images = []) {
        let now = 100000;
        let timerId = 0;
        const timers = new Map();
        const calls = [];
        const windowEvents = {};
        const documentEvents = {};
        const buttons = ['all', '420', '440'].map(queue => new Element({ queue }));
        const sidebarRank = new Element();
        const sidebarIcon = new Element();
        const panels = new Map(cards.map((entry, index) => [
            `match-details-${index + 1}`, new Element(),
        ]));
        const document = {
            querySelector: () => null,
            querySelectorAll: selector => {
                if (selector === '.match-entry') return cards;
                if (selector === '.queue-filter') return buttons;
                if (selector === '[data-sidebar-rank="RANKED_SOLO_5x5"]') return [sidebarRank];
                if (selector === '[data-sidebar-rank-icon="RANKED_SOLO_5x5"]') return [sidebarIcon];
                if (selector === '.asset img') return images;
                return [];
            },
            getElementById: id => panels.get(id),
            addEventListener(type, handler) { documentEvents[type] = handler; },
        };
        class Params {
            constructor(value = '') {
                this.values = new Map(value.replace(/^\?/, '').split('&').filter(Boolean)
                    .map(pair => pair.split('=').map(decodeURIComponent)));
            }
            get(key) { return this.values.get(key) ?? null; }
            set(key, value) { this.values.set(key, value); }
            delete(key) { this.values.delete(key); }
        }
        class TestURL {
            constructor(value) { this.searchParams = new Params(value.split('?')[1]); }
        }
        class Clock extends Date {
            static now() { return now; }
        }
        const window = {
            innerHeight: 800, location: { search, href: `https://local.test/matches${search}` },
            history: { replaceState() {} },
            addEventListener: (type, handler) => { windowEvents[type] = handler; },
            getSelection: () => '',
        };
        const fetch = (url, options) => new Promise((resolve, reject) => calls.push({ url, options, resolve, reject }));
        const execute = new Function(
            'document', 'window', 'fetch', 'URL', 'URLSearchParams', 'Date',
            'setTimeout', 'clearTimeout', 'HTMLImageElement', source,
        );
        execute(document, window, fetch, TestURL, Params, Clock,
            (handler, delay) => {
                const id = ++timerId;
                timers.set(id, { handler, at: now + delay });
                return id;
            }, id => timers.delete(id), Element);
        return {
            calls, buttons, sidebarRank, sidebarIcon, panels, windowEvents, documentEvents,
            async advance(seconds) {
                now += seconds * 1000;
                for (const [id, timer] of [...timers]) {
                    if (timer.at <= now) {
                        timers.delete(id);
                        timer.handler();
                    }
                }
                await settle();
            },
            async respond(index, summary, retryAfter = '0') {
                calls[index].resolve({
                    ok: true, headers: { get: () => retryAfter }, json: async () => summary,
                });
                await settle();
            },
        };
    }
    const results = [];
    const cards = [card(1), card(2, { queue: '440' })];
    const state = browser(cards, '?queue=420');
    assert(state.calls.length === 0, 'Opening match history must not request current ranks');
    results.push('match history makes no rank requests');
    assert(cards[1].hidden, 'Queue filters must hide nonmatching matches');
    state.buttons[0].events.click();
    assert(!cards[1].hidden, 'All games must restore filtered matches');
    assert(state.calls.length === 0, 'Filtering must not request current ranks');
    results.push('filters use saved match data without requests');
    cards[0].children['.match-card'].events.click({ target: { closest: () => true } });
    assert(!cards[0].children['.expand-match'].getAttribute('aria-expanded'), 'Player links must not expand the scoreboard');
    cards[0].children['.match-card'].events.click({ target: { closest: () => false } });
    assert(cards[0].children['.expand-match'].getAttribute('aria-expanded') === 'true', 'Match cards must still expand');
    assert(!state.panels.get('match-details-1').hidden, 'Expanded match details must be visible');
    results.push('player links remain clickable and match details expand');
    const brokenIcon = new Element({ championName: 'FiddleSticks' });
    brokenIcon.src = 'https://ddragon.leagueoflegends.com/cdn/16.18.1/img/champion/FiddleSticks.png';
    brokenIcon.complete = true;
    brokenIcon.naturalWidth = 0;
    brokenIcon.closest = () => true;
    brokenIcon.parentElement = new Element();
    const iconState = browser([], '', [brokenIcon]);
    assert(brokenIcon.src.endsWith('/Fiddlesticks.png'), 'Broken champion URL must use the Data Dragon filename');
    assert(iconState.calls.length === 0, 'Known filename correction must not fetch per icon');
    results.push('broken champion icon uses canonical Data Dragon filename');
    const unusualIcon = new Element({ championName: 'OddCase' });
    unusualIcon.src = 'https://ddragon.leagueoflegends.com/cdn/16.18.1/img/champion/OddCase.png';
    unusualIcon.complete = true;
    unusualIcon.naturalWidth = 0;
    unusualIcon.closest = () => true;
    unusualIcon.parentElement = new Element();
    const manifestState = browser([], '', [unusualIcon]);
    assert(manifestState.calls.length === 1, 'Unknown icon mismatch loads one patch manifest');
    await manifestState.respond(0, {
        data: { Oddcase: { id: 'Oddcase', image: { full: 'Oddcase.png' } } },
    });
    assert(unusualIcon.src.endsWith('/Oddcase.png'), 'Manifest filename replaces a broken icon URL');
    results.push('other broken champion icons use patch metadata');
    return results;
}

if (typeof module !== 'undefined' && require.main === module) {
    const fs = require('node:fs');
    const path = require('node:path');
    const source = fs.readFileSync(path.join(__dirname, '../rift_analytics/static/match_history.js'), 'utf8');
    runMatchesTests(source).then(results => {
        for (const result of results) console.log(`PASS ${result}`);
        console.log(`${results.length} JavaScript checks passed`);
    }).catch(error => {
        console.error(error);
        process.exitCode = 1;
    });
}
