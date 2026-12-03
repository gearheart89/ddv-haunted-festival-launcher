'use strict';

function festivalWellSinglePlayer(session) {
    // A provider is also allocated for ordinary online single-player saves.
    // PeerType.None (0) and a disconnected provider mean no multiplayer session.
    return !session.networkProfile && (!session.providerPresent ||
        (session.peerType === 0 && session.connected === false));
}

// This controller is also exercised without Frida by test_well_fix.js.
function createFestivalWellController(io) {
    let target = null, enabled = false, stopped = false, nextFind = 0, nextRepair = 0;
    function release() {
        enabled = false;
        if (target) io.release(target);
        target = null;
    }
    return {
        tick(root, now) {
            if (stopped) return;
            enabled = false;
            const location = io.location(root);
            if (!location || !location.singlePlayer || location.scene !== 1540000195) {
                release();
                nextFind = 0;
                return;
            }
            if (target && !io.alive(target)) { release(); nextFind = 0; }
            if (!target) {
                if (now < nextFind) return;
                nextFind = now + 10000;
                target = io.find();
                if (!target) return;
                nextRepair = 0;
            }
            enabled = true;
            // Never replace materials captured by an in-progress fading context.
            if (!target.ready && now >= nextRepair && io.activeContexts(target) === 0) {
                nextRepair = now + 10000;
                if (io.repair(target)) {
                    target.ready = true;
                    io.ready();
                }
            }
        },
        suppress(owner) {
            return !stopped && enabled && target !== null &&
                io.same(owner, target.owner) && io.alive(target);
        },
        stop() { stopped = true; release(); }
    };
}

function createFestivalWellFix(runtime) {
    const {api, n, klass, method, field, call, unbox, pin, unpin, publish} = runtime;
    const parent = n('class_get_parent', 'pointer', ['pointer']);
    const className = n('class_get_name', 'pointer', ['pointer']);
    const getClassType = n('class_get_type', 'pointer', ['pointer']);
    const getTypeObject = n('type_get_object', 'pointer', ['pointer']);
    const methods = n('class_get_methods', 'pointer', ['pointer', 'pointer']);
    const methodName = n('method_get_name', 'pointer', ['pointer']);
    const arity = n('method_get_param_count', 'uint', ['pointer']);
    const paramType = n('method_get_param', 'pointer', ['pointer', 'uint']);
    const typeName = n('type_get_name', 'pointer', ['pointer']);
    const stringNew = n('string_new', 'pointer', ['pointer']);
    const cache = new Map();
    let hook = null, controller = null, stopped = false, warned = false;
    const transientHandles = [];
    function integer(v) { const p = Memory.alloc(4); p.writeS32(v); return p; }
    function text(p) { return p.isNull() ? '' : p.add(20).readUtf16String(p.add(16).readS32()); }
    function inherited(k, name, count) {
        while (!k.isNull()) {
            try { return method(k, name, count); } catch (e) {
                if (!e.message.startsWith('Required method unavailable:')) throw e;
            }
            k = parent(k);
        }
        throw Error('Required method unavailable: ' + name);
    }
    function invoke(o, name, args = []) {
        const key = o.readPointer() + ':' + name + ':' + args.length;
        if (!cache.has(key)) cache.set(key, inherited(o.readPointer(), name, args.length));
        return call(cache.get(key), o, args);
    }
    function member(o, name, expected = null) {
        return o.add(n('field_get_offset', 'int', ['pointer'])(field(o.readPointer(), name, expected)));
    }
    function bool(o, name) { return !!unbox(invoke(o, name)).readU8(); }
    function number(o, name) { return unbox(invoke(o, name)).readS32(); }
    function name(o) { return text(invoke(o, 'get_name')); }
    function alive(o) { return !o.isNull() && !o.add(16).readPointer().isNull(); }
    function typed(k, label, signature) {
        const it = Memory.alloc(8); it.writePointer(ptr(0)); let m;
        while (!(m = methods(k, it)).isNull()) {
            if (methodName(m).readCString() !== label || arity(m) !== signature.length) continue;
            if (signature.every((t, i) => typeName(paramType(m, i)).readCString() === t)) return m;
        }
        throw Error('Required method unavailable: ' + label + '(' + signature.join(',') + ')');
    }
    const objectClass = klass('UnityEngine', 'Object');
    const finder = typed(objectClass, 'FindObjectsOfType', ['System.Type', 'System.Boolean']);
    const itemType = getTypeObject(getClassType(klass('Mdl.Items', 'ItemScript')));
    const componentType = getTypeObject(getClassType(klass('UnityEngine', 'Component')));
    const managerType = getTypeObject(getClassType(klass('', 'CameraObjectDither')));
    const materialType = getTypeObject(getClassType(klass('UnityEngine', 'Material')));
    const resources = klass('UnityEngine', 'Resources');
    const allResources = typed(resources, 'FindObjectsOfTypeAll', ['System.Type']);
    const materialClass = klass('UnityEngine', 'Material');
    const keywordMethod = typed(materialClass, 'IsKeywordEnabled', ['System.String']);
    const keyword = stringNew(Memory.allocUtf8String('LOD_FADE_CROSSFADE'));
    const permanentHandles = [pin(keyword, 0), pin(itemType, 0), pin(componentType, 0),
                              pin(managerType, 0), pin(materialType, 0)];
    function array(a, max) {
        if (a.isNull()) throw Error('Missing well-repair collection');
        // runtime_invoke return values are not roots once control returns to JS.
        // Keep collection elements reachable across subsequent managed calls.
        transientHandles.push(pin(a, 0));
        const count = a.add(24).readU64().toNumber();
        if (count > max) throw Error('Unexpected well-repair collection size');
        return Array.from({length: count}, (_, i) => a.add(32 + i * 8).readPointer());
    }
    function find(type, max) { return array(call(finder, ptr(0), [type, integer(0)]), max); }
    function hasKeyword(m) { return !!unbox(call(keywordMethod, m, [keyword])).readU8(); }
    function release(target) { while (target.handles.length) unpin(target.handles.pop()); }
    function keep(target, o) { target.handles.push(pin(o, 0)); return o; }
    function disable(error) {
        if (stopped) return;
        stop();
        if (!warned) { warned = true; publish('well_warning', {detail: error.message, stack: error.stack}); }
    }
    function stop() {
        if (stopped) return;
        stopped = true;
        if (hook) { hook.detach(); hook = null; }
        if (controller) controller.stop();
        while (transientHandles.length) unpin(transientHandles.pop());
        while (permanentHandles.length) unpin(permanentHandles.pop());
        // As with the festival date, the repaired materials can remain for this
        // game session. No native objects or game-owned materials are destroyed.
    }
    controller = createFestivalWellController({
        location(root) {
            const mdl = member(root, '_client', 32).readPointer();
            if (mdl.isNull()) return null;
            // Resolve the client by its declared type rather than guessing offsets.
            const fs = n('class_get_fields', 'pointer', ['pointer', 'pointer']);
            const ft = n('field_get_type', 'pointer', ['pointer']);
            const fo = n('field_get_offset', 'int', ['pointer']);
            const it = Memory.alloc(8); it.writePointer(ptr(0)); let f, client = ptr(0);
            while (!(f = fs(mdl.readPointer(), it)).isNull()) {
                if (typeName(ft(f)).readCString() === 'Meta.Online.Client') {
                    if (!client.isNull()) throw Error('Ambiguous online client');
                    client = mdl.add(fo(f)).readPointer();
                }
            }
            if (client.isNull() || member(client, '<IsProfileAndSimulatorInitialized>k__BackingField', 208).readU8() !== 1) return null;
            const profile = member(client, 'profile', 184).readPointer();
            if (profile.isNull()) return null;
            const provider = member(profile, '<MultiplayerDataProvider>k__BackingField', 376).readPointer();
            const singlePlayer = festivalWellSinglePlayer({
                networkProfile: member(profile, '<IsProfileFromNetwork>k__BackingField', 217).readU8() !== 0,
                providerPresent: !provider.isNull(),
                peerType: provider.isNull() ? null : number(provider, 'get_PeerType'),
                connected: provider.isNull() ? false : bool(provider, 'get_IsConnected')
            });
            const player = member(profile, 'player_', 40).readPointer();
            return {singlePlayer, scene: player.isNull() ? 0 : member(player, '<CurrentScene>k__BackingField', 616).readS32()};
        },
        find() {
            const matches = find(itemType, 100000).filter(i => number(i, 'get_Item') === 20300081);
            if (!matches.length) return null;
            if (matches.length !== 1) throw Error('Festival well is not unique');
            const target = {owner: null, handles: [], renderers: [], ready: false, manager: null};
            try {
                const go = invoke(matches[0], 'get_gameObject');
                if (name(go) !== 'FastTravelWell_HauntedFestival2025(Clone)') throw Error('Unexpected festival well object');
                function walk(t, depth) {
                    if (depth > 12) throw Error('Unexpected festival well hierarchy');
                    const object = invoke(t, 'get_gameObject'), label = name(object);
                    for (const cp of array(invoke(object, 'GetComponents', [componentType]), 100)) {
                        if (cp.isNull()) continue;
                        const type = className(cp.readPointer()).readCString();
                        if (object.equals(go) && type === 'GridObjectScript') {
                            if (target.owner) throw Error('Duplicate festival well owner');
                            target.owner = keep(target, cp);
                        }
                        if (type === 'MeshRenderer' && /^CocoInspiredWishingWell_(?:Petals_)?LOD[01]$/.test(label)) {
                            target.renderers.push(keep(target, cp));
                        }
                    }
                    const count = number(t, 'get_childCount');
                    if (count > 180) throw Error('Unexpected festival well child count');
                    for (let i = 0; i < count; i++) walk(invoke(t, 'GetChild', [integer(i)]), depth + 1);
                }
                walk(invoke(go, 'get_transform'), 0);
                if (!target.owner || target.renderers.length !== 4) throw Error('Festival well does not match the tested structure');
                const should = inherited(target.owner.readPointer(), 'ShouldDither', 0);
                if (!should.readPointer().equals(api.base.add(0xe9e280))) throw Error('Unsupported festival well fading method');
                if (!hook) hook = Interceptor.attach(should.readPointer(), {
                    onEnter(args) { this.suppress = controller.suppress(args[0]); },
                    onLeave(result) { if (this.suppress) result.replace(ptr(0)); }
                });
                return target;
            } catch (e) { release(target); throw e; }
        },
        alive(target) { return alive(target.owner) && target.renderers.every(alive); },
        same(a, b) { return a.equals(b); },
        activeContexts(target) {
            if (!target.manager || !alive(target.manager)) {
                const managers = find(managerType, 10);
                if (!managers.length) return 1; // Wait for the camera manager.
                if (managers.length !== 1) throw Error('Unexpected camera fading managers');
                target.manager = keep(target, managers[0]);
            }
            const contexts = member(target.manager, 'ditherContexts', 48).readPointer();
            let count = 0;
            for (let i = 0, length = number(contexts, 'get_Count'); i < length; i++) {
                if (length > 1000) throw Error('Unexpected camera fading context count');
                const context = invoke(contexts, 'get_Item', [integer(i)]);
                const iface = member(context, 'ditherableObjectInterface', 16).readPointer();
                if (iface.equals(target.owner)) { count++; continue; }
                const object = invoke(iface, 'GetDitherableGameObject');
                if (name(object) === 'SmallWell_Coco_Completed(Clone)') count++;
            }
            return count;
        },
        repair(target) {
            const mats = target.renderers.map(r => {
                const list = array(invoke(r, 'get_sharedMaterials'), 10);
                if (list.length !== 1 || list[0].isNull()) throw Error('Unexpected festival well materials');
                return list[0];
            });
            if (!mats.some(hasKeyword)) return true;
            const sources = new Map();
            for (const m of array(call(allResources, ptr(0), [materialType]), 100000)) {
                const label = name(m);
                if (label !== 'CocoInspiredWishingWell' && label !== 'UnderbushRugs') continue;
                if (sources.has(label) || hasKeyword(m)) throw Error('Festival well source materials are not clean and unique');
                sources.set(label, m);
            }
            if (sources.size !== 2) return false; // Assets may still be streaming.
            const desired = mats.map(m => {
                const label = name(m);
                if (label === 'CocoInspiredWishingWell (Instance)' || label === 'CocoInspiredWishingWell') return sources.get('CocoInspiredWishingWell');
                if (label === 'UnderbushRugs (Instance)' || label === 'UnderbushRugs') return sources.get('UnderbushRugs');
                throw Error('Unexpected festival well material identity');
            });
            const guards = [...mats, ...desired].map(m => pin(m, 0));
            try {
                try {
                    target.renderers.forEach((r, i) => invoke(r, 'set_sharedMaterial', [desired[i]]));
                    if (target.renderers.some(r => hasKeyword(invoke(r, 'get_sharedMaterial')))) throw Error('Festival well repair verification failed');
                } catch (e) {
                    target.renderers.forEach((r, i) => invoke(r, 'set_sharedMaterial', [mats[i]]));
                    throw e;
                }
            } finally { guards.forEach(handle => unpin(handle)); }
            publish('well_repaired', {item: 20300081, scene: 1540000195});
            return true;
        },
        release,
        ready() { publish('well_ready', {item: 20300081, scene: 1540000195, detail: 'Festival well camera fading has one owner.'}); }
    });
    return {
        tick(root, now) {
            if (!stopped) {
                try { controller.tick(root, now); } catch (e) { disable(e); }
                finally { while (transientHandles.length) unpin(transientHandles.pop()); }
            }
        },
        stop
    };
}

if (typeof module !== 'undefined') module.exports = {createFestivalWellController, festivalWellSinglePlayer};
