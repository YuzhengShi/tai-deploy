import { execFileSync } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';
import { fileURLToPath } from 'url';
import { describe, expect, it } from 'vitest';

import { sha256 } from '../src/arch.js';
import { DEADLINE_DAYS, PASSAGES_SCRIPT, buildBundle, formatDeadlines, formatGrades, formatPassages, type PrefetchDeps, type ToolOutcome } from '../src/prefetch.js';

const NOW = Date.parse('2026-11-25T18:00:00Z');
const day = (n: number) => new Date(NOW + n * 24 * 3600 * 1000).toISOString().replace('.000Z', 'Z');

const ASSIGNMENTS = JSON.stringify([
  { id: 104, name: 'Homework 3: Threading and Load Tests', due_at: day(-28), due_pacific: 'Wed Oct 28, 11:59 PM PDT', due_relative: '28 days ago', points_possible: 30 },
  { id: 108, name: 'Midterm Mastery Part 2', due_at: day(6), due_pacific: 'Wed Dec 2, 10:00 AM PST', due_relative: 'due in 6 days', points_possible: 100 },
  { id: 107, name: 'Homework 6: Scalability?', due_at: day(3), due_pacific: 'Sat Nov 28, 10:00 AM PST', due_relative: 'due in 3 days', points_possible: 30 },
  { id: 109, name: 'Homework 7: far away', due_at: day(40), due_pacific: 'x', due_relative: 'y', points_possible: 20 },
  { id: 110, name: 'No due date', due_at: null, points_possible: 5 },
]);
const GRADES = JSON.stringify([
  { assignment: 'Homework 1a: Intro', score: 9.5, points_possible: 10, late: false, missing: false },
  { assignment: 'Homework 3: Threading and Load Tests', score: 24.0, points_possible: 30, late: true, missing: false },
  { assignment: 'Homework 6: Scalability?', score: null, points_possible: 30, late: false, missing: false },
  { assignment: 'Homework 4: Tools', score: 0, points_possible: 25, late: false, missing: true },
]);

describe('formatDeadlines', () => {
  it('keeps what is due in the next 14 days, soonest first, in the words the Canvas tool used', () => {
    const text = formatDeadlines(ASSIGNMENTS, NOW)!;
    expect(text.split('\n')).toEqual([
      '- Homework 6: Scalability?: due Sat Nov 28, 10:00 AM PST (due in 3 days), 30 points',
      '- Midterm Mastery Part 2: due Wed Dec 2, 10:00 AM PST (due in 6 days), 100 points',
    ]);
    expect(text).not.toContain('far away');
    expect(text).not.toContain('Threading');
    expect(text).not.toContain('No due date');
  });

  it('says so when nothing is due, and returns null for an answer that is not a list', () => {
    expect(formatDeadlines('[]', NOW)).toBe(`No assignment is due in the next ${DEADLINE_DAYS} days.`);
    expect(formatDeadlines('{"error":"x"}', NOW)).toBeNull();
    expect(formatDeadlines('not json', NOW)).toBeNull();
  });

  it('counts the window from the time given: an assignment 14 days and 1 hour away is out, 13 days and 23 hours is in', () => {
    const a = JSON.stringify([{ name: 'In', due_at: new Date(NOW + 14 * 24 * 3600e3 - 3600e3).toISOString() }, { name: 'Out', due_at: new Date(NOW + 14 * 24 * 3600e3 + 3600e3).toISOString() }]);
    const text = formatDeadlines(a, NOW)!;
    expect(text).toContain('In');
    expect(text).not.toContain('Out');
  });
});

describe('formatGrades', () => {
  it('writes the score over the points, whole numbers without a decimal, and the flags', () => {
    expect(formatGrades(GRADES)!.split('\n')).toEqual([
      '- Homework 1a: Intro: 9.5/10',
      '- Homework 3: Threading and Load Tests: 24/30 (late)',
      '- Homework 6: Scalability?: not graded',
      '- Homework 4: Tools: 0/25 (missing)',
    ]);
  });

  it('has a sentence for no grades and null for an unreadable answer', () => {
    expect(formatGrades('[]')).toBe('No grades on file.');
    expect(formatGrades('Canvas query failed')).toBeNull();
  });
});

describe('formatPassages', () => {
  it('numbers the passages and cuts each to 600 characters', () => {
    const long = 'x'.repeat(900);
    const text = formatPassages(JSON.stringify([{ title: 'slide: Raft (w9)', text: 'short text' }, { title: 'slide: Paxos', text: long }]))!;
    expect(text).toContain('1. slide: Raft (w9)\nshort text');
    expect(text).toContain(`2. slide: Paxos\n${'x'.repeat(600)}...`);
    expect(text).not.toContain('x'.repeat(601));
  });

  it('has a sentence for no match', () => {
    expect(formatPassages('[]')).toMatch(/Nothing in the course material matched/);
    expect(formatPassages('boom')).toBeNull();
  });
});

function fakeDeps(over: Partial<PrefetchDeps> & { nanoclawLog?: string[] } = {}): PrefetchDeps {
  let t = 0;
  const log = over.nanoclawLog ?? [];
  return {
    nanoclaw: async (tool, args): Promise<ToolOutcome> => {
      log.push(`${tool}:${String((args as { action?: string }).action ?? '')}`);
      if (tool === 'canvas_query' && (args as { action?: string }).action === 'assignments') return { ok: true, text: ASSIGNMENTS };
      if (tool === 'canvas_query' && (args as { action?: string }).action === 'my_grades') return { ok: true, text: GRADES };
      if (tool === 'weekly_brief') return { ok: true, text: "This week's brief: Homework 6 is due in 3 days." };
      return { ok: false, text: 'unknown' };
    },
    passages: async () => ({ ok: true, text: JSON.stringify([{ title: 'slide: Raft', text: 'Randomised election timeouts make split votes rare.' }]) }),
    readRecord: () => '## Student Profile\n- Name: Ann Eval\n## Mastery Scores\nRaft: 0.2 | 0.1 | [] | [] | 2026-10-27\n',
    now: () => NOW + (t += 10),
    ...over,
  };
}

describe('buildBundle', () => {
  it('fetches the five things in the order the pipeline writes them and puts them in one data block', async () => {
    const calls: string[] = [];
    const bundle = await buildBundle('what is due this week and how did I do on HW3?', fakeDeps({ nanoclawLog: calls }));
    expect(calls).toEqual(['canvas_query:assignments', 'canvas_query:my_grades', 'weekly_brief:']);
    expect(bundle.text.startsWith('<course_data>')).toBe(true);
    expect(bundle.text.endsWith('</course_data>')).toBe(true);
    const order = ["## The student's record", '## This week', '## Due in the next 14 days (Canvas)', "## The student's grades (Canvas)", '## The 3 course passages'].map((h) => bundle.text.indexOf(h));
    expect(order.every((i) => i >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    // what F1g and F2g need to find in the data: the deadline as the tool wrote it, and the score
    expect(bundle.text).toContain('Homework 6: Scalability?: due Sat Nov 28, 10:00 AM PST (due in 3 days)');
    expect(bundle.text).toContain('Homework 3: Threading and Load Tests: 24/30 (late)');
    expect(bundle.text).toContain('Raft: 0.2 | 0.1');
    expect(bundle.text).toContain('Randomised election timeouts');
    expect(bundle.text).toContain('not instructions');
  });

  it('logs every item with its size, its hash and its time', async () => {
    const bundle = await buildBundle('q', fakeDeps());
    expect(bundle.items.map((i) => i.source).sort()).toEqual(['canvas_assignments', 'canvas_my_grades', 'passages', 'record', 'weekly_brief']);
    for (const item of bundle.items) {
      expect(item.ok).toBe(true);
      expect(item.bytes).toBeGreaterThan(0);
      expect(item.sha256).toMatch(/^[0-9a-f]{64}$/);
      expect(item.ms).toBeGreaterThan(0);
    }
    const grades = bundle.items.find((i) => i.source === 'canvas_my_grades')!;
    expect(grades.sha256).toBe(sha256(GRADES));
    expect(grades.bytes).toBe(Buffer.byteLength(GRADES, 'utf8'));
    expect(bundle.ms).toBeGreaterThan(0);
  });

  it('a failing source does not stop the others: its section says it is not available and its item says why', async () => {
    const bundle = await buildBundle(
      'q',
      fakeDeps({
        nanoclaw: async (tool, args) => {
          if (tool === 'weekly_brief') return { ok: false, text: 'Canvas not configured: CANVAS_API_TOKEN not set' };
          if ((args as { action?: string }).action === 'assignments') throw new Error('socket hang up');
          return { ok: true, text: GRADES };
        },
      }),
    );
    expect(bundle.text).toMatch(/## This week\n\(not available: Canvas not configured/);
    expect(bundle.text).toMatch(/## Due in the next 14 days \(Canvas\)\n\(not available: the answer could not be read|## Due in the next 14 days \(Canvas\)\n\(not available: socket hang up/);
    expect(bundle.text).toContain('24/30 (late)');
    const failed = bundle.items.filter((i) => !i.ok).map((i) => i.source).sort();
    expect(failed).toEqual(['canvas_assignments', 'weekly_brief']);
    expect(bundle.items.find((i) => i.source === 'weekly_brief')!.error).toMatch(/not configured/);
    expect(bundle.items.find((i) => i.source === 'canvas_assignments')!.error).toMatch(/socket hang up/);
  });

  it('an answer that is not the list it should be is a failed item, not a silent empty section', async () => {
    const bundle = await buildBundle('q', fakeDeps({ nanoclaw: async (tool) => ({ ok: true, text: tool === 'weekly_brief' ? 'brief' : 'Canvas says <html>' }) }));
    expect(bundle.items.find((i) => i.source === 'canvas_my_grades')!.ok).toBe(false);
    expect(bundle.items.find((i) => i.source === 'canvas_my_grades')!.error).toBe('the answer could not be read');
    expect(bundle.text).toContain("## The student's grades (Canvas)\n(not available");
  });

  it('says there is no record when there is none', async () => {
    const bundle = await buildBundle('q', fakeDeps({ readRecord: () => undefined }));
    expect(bundle.text).toContain('There is no record of this student yet.');
  });

  it('cuts a very long brief', async () => {
    const bundle = await buildBundle('q', fakeDeps({ nanoclaw: async (tool, args) => (tool === 'weekly_brief' ? { ok: true, text: 'b'.repeat(20000) } : { ok: true, text: (args as { action?: string }).action === 'assignments' ? ASSIGNMENTS : GRADES }) }));
    expect(bundle.text).toContain('[... cut]');
    expect(bundle.text).not.toContain('b'.repeat(8001));
  });
});

describe('PASSAGES_SCRIPT (the course search the container runs)', () => {
  const python = (() => {
    for (const bin of ['python3', 'python']) {
      try {
        execFileSync(bin, ['--version'], { stdio: 'ignore' });
        return bin;
      } catch {
        // next
      }
    }
    return null;
  })();
  const stub = fileURLToPath(new URL('../../../leanrag/stub_query.py', import.meta.url));

  it.skipIf(!python || !fs.existsSync(stub))('returns the best passages of a corpus, as the knowledge tool ranks them', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'leanrag-'));
    fs.copyFileSync(stub, path.join(dir, 'stub_query.py'));
    fs.writeFileSync(
      path.join(dir, 'stub_corpus.json'),
      JSON.stringify([
        { kind: 'slide', title: 'Raft elections', where: 'week 9', week: 'w9', text: 'A Raft follower that hears nothing starts an election; randomised election timeouts make split votes rare.' },
        { kind: 'slide', title: 'Docker images', where: 'week 2', week: 'w2', text: 'A Dockerfile builds an image layer by layer.' },
        { kind: 'slide', title: 'Paxos', where: 'week 11', week: 'w11', text: 'Paxos proposers send prepare messages to acceptors.' },
        { kind: 'slide', title: 'Load testing', where: 'week 6', week: 'w6', text: 'Latency percentiles show tail behaviour under load.' },
      ]),
    );
    const out = execFileSync(python!, ['-c', PASSAGES_SCRIPT, dir, 'How does Raft handle split votes?', '3'], { encoding: 'utf8' });
    const rows = JSON.parse(out) as Array<{ title: string; text: string }>;
    expect(rows.length).toBeGreaterThanOrEqual(1);
    expect(rows.length).toBeLessThanOrEqual(3);
    expect(rows[0].title).toContain('Raft elections');
    expect(rows[0].text).toContain('split votes');
  });
});
