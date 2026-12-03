'use strict';
const assert = require('node:assert/strict');
const {test} = require('node:test');
const {createFestivalWellController, festivalWellSinglePlayer} = require('./well_fix.js');

test('allocated but disconnected provider is single-player (live-game regression)', () => {
    assert.equal(festivalWellSinglePlayer({networkProfile: false,
        providerPresent: true, peerType: 0, connected: false}), true);
    assert.equal(festivalWellSinglePlayer({networkProfile: false, providerPresent: false}), true);
});

test('network profiles, active peers, connected and unknown sessions are excluded', () => {
    assert.equal(festivalWellSinglePlayer({networkProfile: true, providerPresent: false}), false);
    for (const peerType of [1, 2, 4, 6, 7, -1, undefined]) {
        assert.equal(festivalWellSinglePlayer({networkProfile: false,
            providerPresent: true, peerType, connected: false}), false);
    }
    assert.equal(festivalWellSinglePlayer({networkProfile: false,
        providerPresent: true, peerType: 0, connected: true}), false);
});

function setup() {
    const owner = {}, otherOwner = {};
    const target = {owner, ready: false};
    const state = {
        location: {scene: 1540000195, singlePlayer: true}, alive: true,
        found: target, active: 0, repaired: true, finds: 0, repairs: 0, releases: 0, ready: 0
    };
    const controller = createFestivalWellController({
        location: () => state.location,
        find() { state.finds++; return state.found; },
        alive: () => state.alive,
        same: (a, b) => a === b,
        activeContexts: () => state.active,
        repair() { state.repairs++; return state.repaired; },
        release() { state.releases++; },
        ready() { state.ready++; }
    });
    return {owner, otherOwner, target, state, controller};
}

test('only exact festival scene and a local single-player profile may discover or repair', () => {
    for (const location of [null, {scene: 1540000000, singlePlayer: true},
        {scene: 1540000197, singlePlayer: true}, {scene: 1540000195, singlePlayer: false}]) {
        const x = setup(); x.state.location = location; x.controller.tick({}, 0);
        assert.equal(x.state.finds, 0); assert.equal(x.state.repairs, 0);
        assert.equal(x.controller.suppress(x.owner), false);
    }
});

test('only the selected outer owner is suppressed; visual child and other wells are untouched', () => {
    const x = setup(); x.controller.tick({}, 0);
    assert.equal(x.controller.suppress(x.owner), true);
    assert.equal(x.controller.suppress(x.otherOwner), false);
    assert.equal(x.controller.suppress({}), false);
    assert.equal(x.state.repairs, 1); assert.equal(x.state.ready, 1);
});

test('existing fade contexts must drain before any material repair', () => {
    const x = setup(); x.state.active = 2; x.controller.tick({}, 0);
    assert.equal(x.controller.suppress(x.owner), true); assert.equal(x.state.repairs, 0);
    x.state.active = 1; x.controller.tick({}, 2000); assert.equal(x.state.repairs, 0);
    x.state.active = 0; x.controller.tick({}, 4000); assert.equal(x.state.repairs, 1);
});

test('ready well is cached and never repeatedly scanned or repaired', () => {
    const x = setup(); for (let t = 0; t < 100000; t += 2000) x.controller.tick({}, t);
    assert.equal(x.state.finds, 1); assert.equal(x.state.repairs, 1); assert.equal(x.state.ready, 1);
});

test('missing streamed well is retried at a bounded rate', () => {
    const x = setup(); x.state.found = null;
    for (let t = 0; t < 10000; t += 2000) x.controller.tick({}, t);
    assert.equal(x.state.finds, 1); assert.equal(x.controller.suppress(x.owner), false);
    x.state.found = x.target; x.controller.tick({}, 10000);
    assert.equal(x.state.finds, 2); assert.equal(x.state.repairs, 1);
});

test('streaming source materials are retried without repeated ready notifications', () => {
    const x = setup(); x.state.repaired = false; x.controller.tick({}, 0);
    x.controller.tick({}, 2000); assert.equal(x.state.repairs, 1); assert.equal(x.state.ready, 0);
    x.state.repaired = true; x.controller.tick({}, 10000); x.controller.tick({}, 12000);
    assert.equal(x.state.repairs, 2); assert.equal(x.state.ready, 1);
});

test('leaving the island releases target ownership and stops suppression immediately on tick', () => {
    const x = setup(); x.controller.tick({}, 0);
    x.state.location = {scene: 1540000000, singlePlayer: true}; x.controller.tick({}, 2000);
    assert.equal(x.controller.suppress(x.owner), false); assert.equal(x.state.releases, 1);
    x.state.location = {scene: 1540000195, singlePlayer: true}; x.controller.tick({}, 4000);
    assert.equal(x.controller.suppress(x.owner), true); assert.equal(x.state.finds, 2);
});

test('destroyed scene objects cannot keep an eligible owner', () => {
    const x = setup(); x.controller.tick({}, 0); x.state.alive = false;
    assert.equal(x.controller.suppress(x.owner), false);
    x.state.found = null; x.controller.tick({}, 2000);
    assert.equal(x.state.releases, 1); assert.equal(x.controller.suppress(x.owner), false);
});

test('stop is idempotent, releases references, and cannot resume suppression', () => {
    const x = setup(); x.controller.tick({}, 0);
    x.controller.stop(); x.controller.stop(); x.controller.tick({}, 10000);
    assert.equal(x.state.releases, 1); assert.equal(x.state.finds, 1);
    assert.equal(x.controller.suppress(x.owner), false);
});
