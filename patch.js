'use strict';
// Loaded only after the host validates the exact build and asset manifest.
const SETTINGS = __SETTINGS__;
let api, n, rootClass, update, rootField, functions, listener, wellFix;
let stopped = false, lastCheck = 0, lastState = '', changed = null, everApplied = false;
const held = [];
function publish(event, detail = {}) { send({event, ...detail}); }
function waiting(detail) {
    if (lastState !== detail) { lastState = detail; publish('waiting', {detail}); }
}
function initialize() {
    if (stopped || listener) return;
    try {
        api = Process.findModuleByName('GameAssembly.dll');
        if (!api) return waiting('Waiting for the game engine');
        if(api.path.replace(/\\/g,'/').toLowerCase()!==SETTINGS.modulePath.replace(/\\/g,'/').toLowerCase()) {
            stopped=true;return publish('failed',{detail:'The loaded engine is not the verified game installation. No changes were made.'});
        }
        n = (key, result, args) => new NativeFunction(api.getExportByName('il2cpp_' + key), result, args);
        const domain = n('domain_get', 'pointer', []), d = domain();
        if (d.isNull()) return waiting('Waiting for game initialization');
        const attach = n('thread_attach', 'pointer', ['pointer']);
        const detach = n('thread_detach', 'void', ['pointer']);
        const current = n('thread_current', 'pointer', []);
        const thread = current().isNull() ? attach(d) : ptr(0);
        try {
            const assemblies = n('domain_get_assemblies','pointer',['pointer','pointer']);
            const image = n('assembly_get_image','pointer',['pointer']);
            const classFromName = n('class_from_name','pointer',['pointer','pointer','pointer']);
            const methods = n('class_get_methods','pointer',['pointer','pointer']);
            const methodName = n('method_get_name','pointer',['pointer']);
            const arity = n('method_get_param_count','uint',['pointer']);
            const fields = n('class_get_fields','pointer',['pointer','pointer']);
            const fieldName = n('field_get_name','pointer',['pointer']);
            const offset = n('field_get_offset','int',['pointer']);
            const staticValue = n('field_static_get_value','void',['pointer','pointer']);
            const invoke = n('runtime_invoke','pointer',['pointer','pointer','pointer','pointer']);
            const unbox = n('object_unbox','pointer',['pointer']);
            const pin = n('gchandle_new','pointer',['pointer','int']);
            const unpin = n('gchandle_free','void',['pointer']);
            function klass(space, name) {
                const size=Memory.alloc(8), list=assemblies(d,size);
                for(let i=0;i<size.readU64().toNumber();i++) {
                    const k=classFromName(image(list.add(i*8).readPointer()),Memory.allocUtf8String(space),Memory.allocUtf8String(name));
                    if(!k.isNull()) return k;
                }
                return ptr(0);
            }
            function method(k,name,count,rva=null) {
                const it=Memory.alloc(8);it.writePointer(ptr(0));let m;
                while(!(m=methods(k,it)).isNull()) if(methodName(m).readCString()===name && arity(m)===count) {
                    if(rva!==null && !m.readPointer().equals(api.base.add(rva))) throw Error('Unsupported method address: '+name);
                    return m;
                }
                throw Error('Required method unavailable: '+name);
            }
            function field(k,name,expected=null) {
                const it=Memory.alloc(8);it.writePointer(ptr(0));let f;
                while(!(f=fields(k,it)).isNull()) if(fieldName(f).readCString()===name) {
                    if(expected!==null && offset(f)!==expected) throw Error('Unsupported field layout: '+name);
                    return f;
                }
                throw Error('Required field unavailable: '+name);
            }
            function call(m,o,args=[]) {
                const a=Memory.alloc(Math.max(8,args.length*8)),e=Memory.alloc(8);e.writePointer(ptr(0));
                args.forEach((v,i)=>a.add(i*8).writePointer(v));
                const value=invoke(m,o,a,e);
                if(!e.readPointer().isNull()) throw Error('The game rejected a festival operation');
                return value;
            }
            rootClass=klass('Mdl.Systems','SystemRoot');
            if(rootClass.isNull()) return waiting('Waiting for game systems');
            rootField=field(rootClass,'<Instance>k__BackingField');
            const cell=Memory.alloc(8);staticValue(rootField,cell);
            if(cell.readPointer().isNull()) return waiting('Waiting for game systems');
            update=method(rootClass,'Update',0,0x1183f90);
            const festivalClass=klass('Definitions','FloatingFestivalData');
            if(festivalClass.isNull()) return waiting('Waiting for festival definitions');
            const getEvent=method(festivalClass,'GetEvent',1,0x370a990);
            const getVisible=method(festivalClass,'IsVisible',1,0x370aa50);
            const getPlayable=method(festivalClass,'IsPlayable',1,0x370ab20);
            field(festivalClass,'targetScene_',80);field(festivalClass,'endDate_',72);
            field(festivalClass,'startDate_',64);field(festivalClass,'teasingDate_',56);
            const key=n('string_new','pointer',['pointer'])(Memory.allocUtf8String(SETTINGS.festival));
            held.push(pin(key,0));
            functions={staticValue,call,method,field,unbox,unpin,pin,klass,attach,detach,current,domain};
            listener=Interceptor.attach(update.readPointer(),{onEnter(args) {
                if(stopped || Date.now()-lastCheck<2000) return;
                const root=Memory.alloc(8);staticValue(rootField,root);
                if(!args[0].equals(root.readPointer())) return;
                lastCheck=Date.now();
                try {
                    const today=new Date(),dateNumber=today.getFullYear()*10000+(today.getMonth()+1)*100+today.getDate();
                    if(!everApplied && dateNumber>20261210) throw Error('This Festival patch expired after December 10, 2026. No changes were made.');
                    if(everApplied && Date.now()>=Number(SETTINGS.extendedEnd)*1000) {
                        if(wellFix) wellFix.stop();
                        stopped=true;publish('expired',{detail:'Festival availability ended at the December 10 cutoff.'});return;
                    }
                    const data=call(getEvent,ptr(0),[key]);
                    if(data.isNull()) return waiting('Waiting for festival data');
                    const end=data.add(72).readPointer(),start=data.add(64).readPointer(),teasing=data.add(56).readPointer();
                    if(end.isNull()||start.isNull()||teasing.isNull()||data.add(80).readS32()!==SETTINGS.scene) throw Error('Festival definition does not match the tested island');
                    field(end.readPointer(),'seconds_',24);
                    if(start.add(24).readS64().toString()!==SETTINGS.start || teasing.add(24).readS64().toString()!==SETTINGS.teasing) throw Error('Unexpected festival schedule');
                    const seconds=end.add(24).readS64().toString();
                    // Run even when the already-patched date is unchanged. This
                    // is a small cached check; world scans occur only on entry
                    // to the exact festival scene or after the well reloads.
                    if(everApplied) {
                        if(!wellFix) {
                            try { wellFix=createFestivalWellFix({api,n,klass,method,field,call,unbox,pin,unpin,publish}); }
                            catch(e) { publish('well_warning',{detail:e.message});wellFix={tick(){},stop(){}}; }
                        }
                        wellFix.tick(root.readPointer(),Date.now());
                    }
                    if(changed && changed.data.equals(data) && seconds===SETTINGS.extendedEnd) return;
                    if(seconds!==SETTINGS.originalEnd && seconds!==SETTINGS.extendedEnd && seconds!==SETTINGS.legacyEnd) throw Error('Festival end date was changed by another tool');
                    const setter=method(end.readPointer(),'set_Seconds',1),value=Memory.alloc(8);
                    const before=seconds;
                    try {
                        value.writeS64(new Int64(SETTINGS.extendedEnd));call(setter,end,[value]);
                        const ticks=Memory.alloc(8);ticks.writeU64(new UInt64((BigInt(Date.now())*10000n+621355968000000000n).toString()));
                        const visible=!!unbox(call(getVisible,data,[ticks])).readU8();
                        const playable=!!unbox(call(getPlayable,data,[ticks])).readU8();
                        if(end.add(24).readS64().toString()!==SETTINGS.extendedEnd||!visible||!playable) throw Error('Festival availability verification failed');
                        // Keep the cached definition reachable without pinning movable heap objects.
                        if(changed) {unpin(changed.handle);changed=null;}
                        changed={data,handle:pin(data,0)};
                        everApplied=true;
                        publish('applied',{festival:SETTINGS.festival,scene:SETTINGS.scene,before,end:SETTINGS.extendedEnd,visible,playable,modulePath:api.path});
                        lastState='applied';
                    } catch(e) {
                        value.writeS64(new Int64(before));call(setter,end,[value]);
                        if(end.add(24).readS64().toString()!==before) throw Error('Festival rollback could not be verified');
                        throw e;
                    }
                } catch(e) { if(wellFix)wellFix.stop();stopped=true;publish('failed',{detail:e.message}); }
            }});
            publish('armed',{modulePath:api.path});
        } finally { if(!thread.isNull()) detach(thread); }
    } catch(e) {
        // Missing exports/assemblies during engine startup are expected briefly.
        waiting('Waiting for game initialization');
        if(e.message.startsWith('Unsupported')||e.message.startsWith('Required method')||e.message.startsWith('Required field')) {
            stopped=true;publish('failed',{detail:e.message});
        }
    }
}
const boot=setInterval(initialize,750);
initialize();
rpc.exports = {
    stop() {
        stopped=true;clearInterval(boot);if(listener) listener.detach();
        if(functions) {
            const thread=functions.current().isNull()?functions.attach(functions.domain()):ptr(0);
            try {
                if(wellFix) {wellFix.stop();wellFix=null;}
                if(changed) {functions.unpin(changed.handle);changed=null;}
                while(held.length) functions.unpin(held.pop());
            } finally {if(!thread.isNull()) functions.detach(thread);}
        }
        // Deliberately leave the verified in-memory date until DDV exits.
        return true;
    }
};
