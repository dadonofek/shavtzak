/**
 * @process shavtzak-playwright-test
 * @description Test the simple schedule filler UI with real Playwright browser interaction.
 * Navigate, screenshot, click, fill slots, verify UX — then fix issues found.
 * @inputs { projectDir: string, appUrl: string }
 * @outputs { success: boolean, score: number, issues: array }
 */

import { defineTask } from '@a5c-ai/babysitter-sdk';

export async function process(inputs, ctx) {
  const {
    projectDir = '/Users/ofek_cubic_mac/Projects/shavtzak',
    appUrl = 'http://localhost:5001'
  } = inputs;

  ctx.log('info', 'Starting Playwright-based UX testing of simple filler');

  // ============================================================================
  // PHASE 1: FIRST IMPRESSION — Open app, screenshot, evaluate layout
  // ============================================================================

  ctx.log('info', 'Phase 1: First impression & layout check');

  const firstImpression = await ctx.task(firstImpressionTask, {
    projectDir,
    appUrl
  });

  // ============================================================================
  // PHASE 2: INTERACTIVE FLOW — Fill 5 slots, test assign/skip/undo
  // ============================================================================

  ctx.log('info', 'Phase 2: Interactive slot filling test');

  const interactiveTest = await ctx.task(interactiveFlowTask, {
    projectDir,
    appUrl
  });

  // ============================================================================
  // PHASE 3: EDGE CASES — Multi-person slots, constraints, keyboard shortcuts
  // ============================================================================

  ctx.log('info', 'Phase 3: Edge case testing');

  const edgeCases = await ctx.task(edgeCaseTask, {
    projectDir,
    appUrl
  });

  // ============================================================================
  // PHASE 4: BREAKPOINT — Review findings before fixing
  // ============================================================================

  const allIssues = [
    ...(firstImpression.issues || []),
    ...(interactiveTest.issues || []),
    ...(edgeCases.issues || [])
  ];

  await ctx.breakpoint({
    question: `Found ${allIssues.length} issues across 3 test phases. Review and approve fixes?`,
    title: 'Test Results Review',
    context: { issues: allIssues }
  });

  // ============================================================================
  // PHASE 5: FIX ISSUES — Apply fixes based on test findings
  // ============================================================================

  if (allIssues.length > 0) {
    ctx.log('info', 'Phase 5: Fixing issues found during testing');

    const fixes = await ctx.task(fixIssuesTask, {
      projectDir,
      appUrl,
      issues: allIssues
    });

    // ============================================================================
    // PHASE 6: RE-TEST — Verify fixes with Playwright
    // ============================================================================

    ctx.log('info', 'Phase 6: Re-testing after fixes');

    const retest = await ctx.task(retestTask, {
      projectDir,
      appUrl
    });

    return {
      success: true,
      initialScore: firstImpression.score || 0,
      finalScore: retest.score || 0,
      issuesFound: allIssues.length,
      issuesFixed: fixes.fixedCount || 0,
      remainingIssues: retest.issues || []
    };
  }

  return {
    success: true,
    score: firstImpression.score || 0,
    issuesFound: 0
  };
}

// ============================================================================
// TASK DEFINITIONS
// ============================================================================

const firstImpressionTask = defineTask('first-impression', (args, taskCtx) => ({
  kind: 'agent',
  title: 'First impression — open app, screenshot, evaluate layout',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'UX tester evaluating an IDF duty schedule filling app',
      task: `Open the schedule filler app at ${args.appUrl} using Playwright MCP browser tools and evaluate the first impression.

Steps:
1. Navigate to ${args.appUrl} using the Playwright browser_navigate tool
2. Take a screenshot of the initial page
3. Take a browser snapshot (accessibility tree) to see all elements
4. Evaluate:
   - Is it immediately clear what slot is being filled? (day, time, task name)
   - Can you see all available people?
   - Is the suggested person clearly highlighted?
   - Is the layout clean and uncluttered?
   - Is Hebrew text correct and RTL working?
   - Are colors distinct enough to tell task types apart?
   - Is the progress bar/stats visible?
   - Are keyboard shortcut hints shown?
5. Score the first impression 1-10
6. List any issues found

Return JSON: {score: number, impression: string, issues: [{severity, description, suggestion}], screenshots: [paths]}`,
      context: { appUrl: args.appUrl, projectDir: args.projectDir },
      instructions: [
        'Use Playwright MCP tools: browser_navigate, browser_take_screenshot, browser_snapshot',
        'Take at least 2 screenshots — full page and zoomed into the people grid',
        'Think like an IDF officer who needs to fill 65 slots quickly',
        'Be specific about what works and what does not',
        'Check that card text is readable (font size, contrast)',
        'Verify the slot header clearly shows day + time + task + people count'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const interactiveFlowTask = defineTask('interactive-flow', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Interactive flow — fill slots, test assign/skip/undo',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'UX tester performing interactive testing of the schedule filler',
      task: `Test the interactive slot-filling flow at ${args.appUrl} using Playwright MCP browser tools.

Steps:
1. Navigate to ${args.appUrl} (or refresh if already open)
2. Take a snapshot to see the current state
3. ASSIGN a person — click on the suggested (green-bordered) person card
4. Take a screenshot after assignment — verify:
   - Did the slot advance to the next one?
   - Did the assignment log update?
   - Did the progress bar move?
   - Did the task count badge update on the assigned person?
5. ASSIGN 2 more people to fill more slots
6. UNDO the last assignment — click the undo button
7. Take a screenshot — verify the undo worked (slot went back)
8. SKIP a slot — click the skip button
9. Take a screenshot — verify it moved to next slot, skipped count shows
10. Try the UNSKIP button if visible
11. Report all findings

Use browser_click to click on elements, browser_snapshot to see the DOM state.
For clicking person cards, use the person's name text as the selector.

Return JSON: {success: boolean, issues: [{severity, description, suggestion}], flow_results: {assign_works, undo_works, skip_works, unskip_works, log_updates, progress_updates}}`,
      context: { appUrl: args.appUrl },
      instructions: [
        'Use Playwright MCP tools: browser_navigate, browser_click, browser_snapshot, browser_take_screenshot',
        'After each action, take a snapshot to verify the DOM updated correctly',
        'Click by text content when possible — use the Hebrew person names',
        'Check for error states — what happens if the click fails?',
        'Verify the assignment log shows the correct assignment text',
        'Check that the slot header changes after each assignment'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const edgeCaseTask = defineTask('edge-cases', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Edge cases — multi-person slots, constraints, keyboard',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'QA tester testing edge cases in the schedule filler',
      task: `Test edge cases in the schedule filler at ${args.appUrl} using Playwright MCP browser tools.

Test these scenarios:

1. MULTI-PERSON SLOT: Skip forward until you reach a slot that needs multiple people (סיור needs 3, כיתת כוננות needs 4). Verify:
   - The header shows "צריך X אנשים (Y/X)"
   - After assigning one person, it stays on the same slot
   - The Y/X counter increments
   - After filling all positions, it auto-advances

2. KEYBOARD SHORTCUTS: Test the keyboard shortcuts:
   - Press Enter — should assign suggested person
   - Press Escape — should skip
   - Press Ctrl+Z — should undo
   Use browser_press_key tool for this.

3. UNAVAILABLE PERSON: Look at the grayed-out cards:
   - Can you tell why each person is unavailable?
   - Are there different visual styles for different reasons?
   - Is the reason text readable?

4. EXPORT: Click the export/download button:
   - Does it trigger a file download?

5. Take screenshots at each step.

Return JSON: {issues: [{severity, description, suggestion}], edge_case_results: {multi_person_works, keyboard_works, unavail_reasons_clear, export_works}}`,
      context: { appUrl: args.appUrl },
      instructions: [
        'Use Playwright MCP tools for all browser interaction',
        'For keyboard shortcuts, use browser_press_key with key names like "Enter", "Escape"',
        'For Ctrl+Z, use browser_press_key with key "Control+z"',
        'Take a screenshot after each edge case test',
        'Be thorough — test each scenario fully before moving to the next'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const fixIssuesTask = defineTask('fix-issues', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Fix issues found during Playwright testing',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Frontend developer fixing UX issues in a scheduling app',
      task: `Fix the issues found during Playwright browser testing of the schedule filler at ${args.projectDir}/simple_filler/.

Issues to fix:
${JSON.stringify(args.issues || [], null, 2)}

For each issue:
1. Read the relevant file (app.py or filler_engine.py)
2. Make the minimal fix
3. Save the file

After all fixes, verify the app still imports correctly:
python3 -c "import sys; sys.path.insert(0, '${args.projectDir}'); from simple_filler.app import app; print('OK')"

Note: The app is running with debug=True so it will auto-reload when files change. No need to restart.

Return JSON: {fixedCount: number, fixes: [{issue, file, change}]}`,
      context: { projectDir: args.projectDir, issues: args.issues },
      instructions: [
        'Read the file before editing',
        'Make minimal targeted fixes',
        'The Flask app has debug auto-reload, so just save the file',
        'Test the import works after changes'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const retestTask = defineTask('retest', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Re-test after fixes with Playwright',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'UX tester doing a final verification pass',
      task: `Do a final verification of the schedule filler at ${args.appUrl} using Playwright MCP browser tools after fixes were applied.

1. Navigate to ${args.appUrl} (the app auto-reloaded with fixes)
2. Take a screenshot
3. Take a snapshot
4. Quick-test: assign one person, undo, skip, check layout
5. Score the overall UX 1-10
6. List any remaining issues

Return JSON: {score: number, issues: [{severity, description, suggestion}], verdict: string}`,
      context: { appUrl: args.appUrl },
      instructions: [
        'Use Playwright MCP browser tools',
        'Compare against the issues that were supposed to be fixed',
        'Take before/after screenshots',
        'Be honest about the final state'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));
