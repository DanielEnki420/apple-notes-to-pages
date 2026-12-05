#!/usr/bin/env node
/*
 * js_harness.js — runs lib/extract.js and lib/to_pages.js (JXA) inside a Node
 * `vm` with MOCKED Apple objects (ObjC bridge, Notes, Pages, delay).
 *
 * LEVEL: mock-based unit test. It exercises the scripts' control flow against
 * scripted behaviour. It does not prove anything about real Notes or Pages.
 *
 * Usage: node js_harness.js <extract|to_pages>   (scenario JSON on stdin,
 *        result JSON on stdout)
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const scenario = JSON.parse(fs.readFileSync(0, 'utf8'));
const which = process.argv[2];
const stderrLog = [];
const mutations = [];

function loadScript(name, ctx) {
  let code = fs.readFileSync(path.join(__dirname, '..', 'lib', name), 'utf8');
  code = code.replace(/^#!.*\n/, '');
  vm.createContext(ctx);
  vm.runInContext(code, ctx, { filename: name });
}

function dollar(files) {
  // $(x) -> wrapper; $() -> empty error pointer
  const fn = function (x) {
    if (x === undefined) return {};
    return { path: x, stringByExpandingTildeInPath: x };
  };
  fn.NSUTF8StringEncoding = 4;
  fn.NSString = { alloc: { initWithUTF8String: function (text) {
    return {
      writeToFileAtomicallyEncodingError: function (p) {
        if (scenario.failWrite && p.indexOf(scenario.failWrite) !== -1) return false;
        fs.writeFileSync(p, text, 'utf8');
        return true;
      },
      dataUsingEncoding: function () { return text; }
    };
  } } };
  fn.NSFileHandle = { fileHandleWithStandardError: { writeData: function (t) { stderrLog.push(String(t)); } } };
  fn.NSFileManager = { defaultManager: Object.assign({
    createDirectoryAtPathWithIntermediateDirectoriesAttributesError: function (p) {
      fs.mkdirSync(p.path, { recursive: true }); return true;
    }
  }, files) };
  return fn;
}

// ---------------------------------------------------------------- extract ----
function runExtract() {
  const s = scenario;
  const counters = { bodyCalls: 0 };
  function guard(obj, label) {          // any write to a Notes object is a violation
    return new Proxy(obj, {
      set(t, k) { mutations.push(label + '.' + String(k)); return true; },
      deleteProperty(t, k) { mutations.push('delete ' + label + '.' + String(k)); return true; }
    });
  }
  function makeFolder(f) {
    const n = f.notes.length;
    const meta = {
      name: () => f.notes.map(x => x.name), id: () => f.notes.map(x => x.id),
      creationDate: () => f.notes.map(x => new Date(x.created || '2024-01-01T00:00:00Z')),
      modificationDate: () => f.notes.map(x => new Date(x.modified || '2024-02-01T00:00:00Z')),
      passwordProtected: () => f.notes.map(x => !!x.locked)
    };
    const notes = new Proxy({}, {
      get(t, prop) {
        if (prop === 'length') return n;
        if (typeof prop === 'string' && /^\d+$/.test(prop)) {
          const spec = f.notes[Number(prop)];
          const one = {
            name: () => spec.name, id: () => { if (spec.idFails) throw new Error('not addressable'); return spec.id; },
            creationDate: () => new Date(spec.created || '2024-01-01T00:00:00Z'),
            modificationDate: () => new Date(spec.modified || '2024-02-01T00:00:00Z'),
            passwordProtected: () => !!spec.locked,
            body: () => {
              counters.bodyCalls++;
              if (spec.bodyThrows) throw new Error('Notes got an error');
              return spec.body === undefined ? null : spec.body;
            },
            attachments: { length: spec.attachments === undefined ? 0 : spec.attachments }
          };
          if (spec.attachmentsThrow) Object.defineProperty(one, 'attachments', { get() { throw new Error('x'); } });
          return guard(one, 'note');
        }
        if (meta[prop]) {
          if (s.collectFails) return () => { throw new Error('collective access failed'); };
          if (f.notes.some(x => x.idFails) && prop === 'id') return () => f.notes.map(x => x.idFails ? undefined : x.id);
          return meta[prop];
        }
        return undefined;
      },
      set(t, k) { mutations.push('notes.' + String(k)); return true; }
    });
    return guard({ name: () => f.name, notes: notes }, 'folder');
  }
  const accounts = s.accounts.map(a => {
    const folders = a.folders.map(makeFolder);
    return guard({ name: () => a.name, folders: folders }, 'account');
  });
  const app = { accounts: accounts };
  const ctx = {
    ObjC: { import: () => {} }, $: dollar({}), Path: x => x,
    Application: () => new Proxy(app, {
      set(t, k, v) { if (k === 'includeStandardAdditions') { t[k] = v; return true; } mutations.push('app.' + String(k)); return true; }
    }),
    console: console, Date: Date, JSON: JSON, String: String, Error: Error, parseInt: parseInt
  };
  loadScript('extract.js', ctx);
  const out = { threw: null };
  try { out.returned = ctx.run([s.workDir, String(s.limit || 0), s.skip || '', s.meta ? 'meta' : '']); }
  catch (e) { out.threw = String(e.message || e); }
  out.bodyCalls = counters.bodyCalls;
  return out;
}

// --------------------------------------------------------------- to_pages ----
function runToPages() {
  const s = scenario;
  let clock = 0;
  const vfs = {};                       // path -> {size schedule}
  (s.preexisting || []).forEach(p => { vfs[p] = { size: [10], born: -1, content: 'USER FILE' }; });
  const calls = { open: 0, export: [], exportProps: [], save: [], close: [], delays: 0 };
  function sizeOf(p) {
    const e = vfs[p]; if (!e) return null;
    if (e.never) return null;
    const age = Math.max(0, clock - e.born);
    if (e.grow) return 100 + Math.floor(age * 10);            // never settles
    return e.size[Math.min(Math.floor(age), e.size.length - 1)];
  }
  const files = {
    fileExistsAtPath: x => (x.path === s.docx) || (sizeOf(x.path) !== null && clock >= vfs[x.path].born),
    attributesOfItemAtPathError: x => ({ js: { NSFileSize: { js: String(sizeOf(x.path) || 0) } } })
  };
  const doc = { close: opts => { calls.close.push(opts); if (s.closeThrows) throw new Error('close failed'); } };
  const pages = {
    open: () => { calls.open++; if (s.openThrows) throw new Error('Pages could not open the file'); return doc; },
    export: (d, o) => {
      calls.export.push(o.to);
      calls.exportProps.push(o.withProperties || {});
      if (s.exportThrows && s.exportThrows.indexOf(o.as) !== -1) throw new Error('export failed: ' + o.as);
      if (vfs[o.to] && vfs[o.to].content === 'USER FILE') vfs[o.to].content = 'OVERWRITTEN';
      const mode = (s.exportMode || {})[o.as] || 'ok';
      if (mode !== 'nofile') vfs[o.to] = { size: [0, 50, 200, 200], born: clock, grow: mode === 'grow', content: 'new' };
    },
    save: (d, o) => {
      calls.save.push(o.in);
      if (s.saveThrows) throw new Error('save failed');
      if (s.saveMode === 'nofile') return;
      const target = o.in + (s.saveSuffix || '.pages-tef');
      vfs[target] = { size: [0, 80, 300, 300], born: clock, grow: s.saveMode === 'grow', content: 'new' };
    }
  };
  const ctx = {
    ObjC: { import: () => {} }, $: dollar(files), Path: x => x,
    Application: () => Object.assign(pages, {}), delay: sec => { calls.delays++; clock += sec; },
    Error: Error, parseInt: parseInt, RegExp: RegExp, Math: Math
  };
  loadScript('to_pages.js', ctx);
  const out = { threw: null };
  try { out.returned = ctx.run([s.docx, s.stageBase, s.container, s.formats, s.quality || 'Good'].concat(
    s.lang === undefined ? [] : [s.lang])); }
  catch (e) { out.threw = String(e.message || e); }
  out.calls = calls;
  out.userFile = (vfs[(s.preexisting || [])[0]] || {}).content || null;
  out.clock = clock;
  return out;
}

const result = which === 'extract' ? runExtract() : runToPages();
result.mutations = mutations;
result.stderr = stderrLog;
process.stdout.write(JSON.stringify(result));
