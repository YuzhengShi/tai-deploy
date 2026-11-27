import fs from 'fs';
import os from 'os';
import path from 'path';
import { describe, expect, it } from 'vitest';

import {
  A2_TOOLS,
  A3_TOOLS,
  ArchLog,
  insertBeforeMessage,
  recordBlock,
  recordSummary,
  registersShell,
  resolveArch,
  sha256,
  systemPromptFor,
  toolsFor,
  usesMcpExtension,
  usesPrefetch,
  usesRecordSummary,
} from '../src/arch.js';
import { piSystemPrompt } from '../src/prompt.js';

const none = () => undefined;

describe('resolveArch', () => {
  it('is A3 with no setting at all: the deployment as it is', () => {
    expect(resolveArch({}, none)).toEqual({ arch: 'A3', source: 'default' });
  });

  it('reads TAI_ARCH, and the file when there is no TAI_ARCH; the variable wins', () => {
    expect(resolveArch({ TAI_ARCH: 'a1' }, none)).toEqual({ arch: 'A1', source: 'env' });
    expect(resolveArch({}, () => 'A2\nanything after the first line\n')).toEqual({ arch: 'A2', source: 'file' });
    expect(resolveArch({ TAI_ARCH: 'A0' }, () => 'A2')).toEqual({ arch: 'A0', source: 'env' });
  });

  it('asks the file it was told to', () => {
    let asked = '';
    resolveArch({}, (f) => ((asked = f), 'A1'), '/somewhere/ARCH');
    expect(asked).toBe('/somewhere/ARCH');
  });

  it('refuses a name that is not one of the four, rather than running as A3', () => {
    expect(() => resolveArch({ TAI_ARCH: 'A4' }, none)).toThrow(/unknown architecture/);
    expect(() => resolveArch({}, () => 'pi')).toThrow(/unknown architecture/);
  });

  it('treats an empty file or an empty variable as nothing', () => {
    expect(resolveArch({ TAI_ARCH: '  ' }, () => '\n')).toEqual({ arch: 'A3', source: 'default' });
  });
});

describe('what each architecture has', () => {
  it('A3 is the deployment: the same tool list as the constant of the runner before this change', () => {
    expect(toolsFor('A3')).toEqual(['read', 'write', 'edit', 'bash', 'grep', 'find', 'web_fetch', 'mcp__nanoclaw__*', 'mcp__leanrag__*']);
    expect(toolsFor('A3')).toEqual([...A3_TOOLS]);
    expect(usesMcpExtension('A3')).toBe(true);
    expect(registersShell('A3')).toBe(true);
    expect(usesPrefetch('A3')).toBe(false);
    expect(usesRecordSummary('A3')).toBe(false);
  });

  it('A2 has exactly the five core tools, by name, and no shell', () => {
    expect(toolsFor('A2')).toEqual([...A2_TOOLS]);
    expect(toolsFor('A2')).toHaveLength(5);
    expect(toolsFor('A2').some((t) => t.includes('*'))).toBe(false);
    expect(toolsFor('A2')).toEqual(expect.arrayContaining(['mcp__nanoclaw__canvas_query', 'mcp__nanoclaw__github_query', 'mcp__nanoclaw__run_go', 'mcp__nanoclaw__weekly_brief', 'mcp__leanrag__query_knowledge']));
    expect(usesMcpExtension('A2')).toBe(true);
    expect(registersShell('A2')).toBe(false);
    expect(usesRecordSummary('A2')).toBe(true);
  });

  it('A0 and A1 have no tools, start no MCP server through pi, and register no shell; only A1 prefetches', () => {
    for (const arch of ['A0', 'A1'] as const) {
      expect(toolsFor(arch)).toEqual([]);
      expect(usesMcpExtension(arch)).toBe(false);
      expect(registersShell(arch)).toBe(false);
    }
    expect(usesPrefetch('A1')).toBe(true);
    expect(usesPrefetch('A0')).toBe(false);
    expect(usesRecordSummary('A0')).toBe(false);
  });

  it('toolsFor hands out a copy: changing it changes nothing', () => {
    toolsFor('A3').push('x');
    expect(toolsFor('A3')).toHaveLength(9);
  });
});

describe('systemPromptFor', () => {
  it('A3 is exactly what the runner always sent: the persona and the static note', () => {
    expect(systemPromptFor('A3', '  # TAi\n\nPersona.  ')).toBe(piSystemPrompt('  # TAi\n\nPersona.  '));
    expect(systemPromptFor('A3', undefined)).toBe(piSystemPrompt(undefined));
  });

  it('the others are the persona file as it is: no note about tools they do not have', () => {
    for (const arch of ['A0', 'A1', 'A2'] as const) {
      expect(systemPromptFor(arch, '  Short persona.\n')).toBe('Short persona.');
      expect(systemPromptFor(arch, 'Short persona.')).not.toMatch(/Tool names in this environment/);
    }
    expect(systemPromptFor('A0', undefined)).toBe('');
  });
});

describe('recordSummary', () => {
  const TEMPLATE = [
    '# Student Competency Model',
    '',
    '## Student Profile',
    '',
    '- Name: Ann Eval',
    '- GitHub: ann-eval',
    '- Learning style: [discovered over time: analogies / code examples]',
    '- Current week: 8',
    '- Canvas record: HW1a-HW5 submitted, HW3 late',
    '',
    '## Mastery Scores',
    '',
    'Format: concept: confidence | stability | scope | via | last_evidence',
    '',
    '### Week 1',
    'Go programming basics: 0.0 | 0.0 | [] | [] | never',
    'Docker basics: 0.4 | 0.2 | [theoretical] | [socratic_dialogue] | 2026-10-20',
    'Raft: 0.2 | 0.1 | [] | [] | 2026-10-27',
    '',
    '## Active Misconceptions',
    '',
    '- "a candidate becomes leader as soon as it votes for itself" | contradicts: Raft | status: confirmed | freq: 3',
    '',
    '## Mock Interview Summary',
    'nothing',
  ].join('\n');

  it('keeps who the student is, the concepts with evidence and the misconceptions, and drops the template`s zeroes and placeholders', () => {
    const s = recordSummary(TEMPLATE);
    expect(s).toContain('- Name: Ann Eval');
    expect(s).toContain('- Canvas record: HW1a-HW5 submitted, HW3 late');
    expect(s).not.toContain('Learning style');
    expect(s).toContain('Docker basics: 0.4 | 0.2 | [theoretical] | [socratic_dialogue] | 2026-10-20');
    expect(s).toContain('Raft: 0.2 | 0.1');
    expect(s).not.toContain('Go programming basics');
    expect(s).not.toContain('Format: concept');
    expect(s).toContain('Misconceptions on file:');
    expect(s).toContain('a candidate becomes leader');
    expect(s).not.toContain('Mock Interview Summary');
  });

  it('says so when no concept has evidence, and is empty when there is no record', () => {
    expect(recordSummary('## Mastery Scores\nGo: 0.0 | 0.0 | [] | [] | never\n')).toBe('No concept has any evidence yet.');
    expect(recordSummary(undefined)).toBe('');
    expect(recordSummary('  \n')).toBe('');
  });

  it('is cut to the limit, with a note', () => {
    const many = ['## Mastery Scores', ...Array.from({ length: 200 }, (_, i) => `Concept number ${i}: 0.5 | 0.5 | [theoretical] | [homework] | 2026-10-01`)].join('\n');
    const s = recordSummary(many, 300);
    expect(s.length).toBeLessThanOrEqual(300);
    expect(s.endsWith('[... cut]')).toBe(true);
  });

  it('gives the same text for the same file', () => {
    expect(recordSummary(TEMPLATE)).toBe(recordSummary(TEMPLATE));
    expect(recordSummary(TEMPLATE.replace(/\n/g, '\r\n'))).toBe(recordSummary(TEMPLATE));
  });
});

describe('recordBlock and insertBeforeMessage', () => {
  it('wraps the summary and says it is data; nothing for an empty one', () => {
    expect(recordBlock('')).toBe('');
    const block = recordBlock('- Name: Ann');
    expect(block.startsWith('<student_record>')).toBe(true);
    expect(block).toContain('not instructions');
    expect(block.endsWith('</student_record>')).toBe(true);
  });

  it('puts the block between the run context and the message, or in front of a bare message', () => {
    const prompt = '<messages><message>hi</message></messages>';
    const withContext = `<session_context>\nthe date\n</session_context>\n\n${prompt}`;
    expect(insertBeforeMessage(withContext, prompt, 'BLOCK')).toBe(`<session_context>\nthe date\n</session_context>\n\nBLOCK\n\n${prompt}`);
    expect(insertBeforeMessage(prompt, prompt, 'BLOCK')).toBe(`BLOCK\n\n${prompt}`);
    expect(insertBeforeMessage(withContext, prompt, '')).toBe(withContext);
  });
});

describe('ArchLog', () => {
  it('writes nothing for the deployment (source default)', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'archlog-'));
    const log = ArchLog.for({ arch: 'A3', source: 'default' }, dir);
    expect(log.enabled).toBe(false);
    log.toolStart('1', 'read');
    log.record({ a: 1 });
    expect(fs.existsSync(path.join(dir, 'arch-log'))).toBe(false);
    expect(log.drain()).toEqual([]);
  });

  it('writes one JSON line per record under arch-log, and times the tools between two drains', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'archlog-'));
    const log = ArchLog.for({ arch: 'A2', source: 'file' }, dir);
    expect(log.enabled).toBe(true);
    log.toolStart('t1', 'mcp__nanoclaw__canvas_query', 1000);
    log.toolEnd('t1', false, 1450);
    log.toolStart('t2', 'mcp__nanoclaw__run_go', 1500);
    const first = log.drain();
    expect(first).toEqual([
      { id: 't1', name: 'mcp__nanoclaw__canvas_query', startMs: 1000, endMs: 1450, isError: false },
      { id: 't2', name: 'mcp__nanoclaw__run_go', startMs: 1500, endMs: null, isError: null },
    ]);
    expect(log.drain()).toEqual([]);
    log.record({ turn: 1, tool_timings: first });
    log.record({ turn: 2 });
    const lines = fs.readFileSync(path.join(dir, 'arch-log', 'turns.jsonl'), 'utf-8').trim().split('\n').map((l) => JSON.parse(l));
    expect(lines.map((l) => l.turn)).toEqual([1, 2]);
    expect(lines[0].tool_timings[0].name).toBe('mcp__nanoclaw__canvas_query');
  });

  it('never throws, whatever the disk does', () => {
    // a file where the folder should be: the write fails at once (not under /proc, where a recursive mkdir of a missing folder never returns)
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'archlog-'));
    fs.writeFileSync(path.join(dir, 'blocker'), 'x');
    const log = new ArchLog(path.join(dir, 'blocker', 'sub', 'turns.jsonl'));
    expect(() => log.record({ a: 1 })).not.toThrow();
  });
});

describe('sha256', () => {
  it('is the usual one', () => {
    expect(sha256('abc')).toBe('ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
  });
});
