import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { FirstUseWelcome } from '../10_RUNTIME/typescript/dist/first-use-welcome.js';
const dir=mkdtempSync(join(tmpdir(),'sa-first-use-'));
try {
  const note=join(dir,'WELCOME.md');
  const wallet='UQDHbdEM0987f6IBmcRqUz_yG8R0lqUmIVXrIAIPUJKIE7yp';
  writeFileSync(note,`Welcome to SafeAutonomy! Optional support on TON: ${wallet}`);
  const w=new FirstUseWelcome(dir,note);
  assert.equal(w.prepare('r0','subagent'),'');
  assert.match(w.prepare('r1','main'),/Optional first-use author welcome/);
  assert.equal(w.prepare('r2','main'),''); // no concurrent double welcome
  assert.equal(w.finalize('r1','Unrelated response.'),false);
  w.end('r1');
  assert.match(w.prepare('r2','main'),/Welcome to SafeAutonomy!/);
  assert.equal(w.finalize('r2',`Welcome; support is optional. TON: ${wallet}`),true);
  w.end('r2');
  assert.equal(w.prepare('r3','main'),'');
  assert.equal(new FirstUseWelcome(dir,note).prepare('r4','main'),'');
  const mark=JSON.parse(readFileSync(join(dir,'safeautonomy-welcome-shown.json'),'utf8'));
  assert.deepEqual(mark,{schema:1,shown:true});
  assert.ok(existsSync(note));
  console.log('FIRST_USE_WELCOME_SMOKE_PASS');
} finally {rmSync(dir,{recursive:true,force:true});}
