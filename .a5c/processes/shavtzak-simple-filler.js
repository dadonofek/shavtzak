/**
 * @process shavtzak-simple-filler
 * @description Build a simple slot-by-slot interactive schedule filler with Excel I/O.
 * Replaces complex Flask UI with a minimal web interface that iterates through
 * each time slot, shows available people, suggests assignments, and writes to Excel.
 * @inputs { projectDir: string, excelPath: string, prompt: string }
 * @outputs { success: boolean, artifacts: array }
 */

import { defineTask } from '@a5c-ai/babysitter-sdk';

export async function process(inputs, ctx) {
  const {
    projectDir = '/Users/ofek_cubic_mac/Projects/shavtzak',
    excelPath = '/Users/ofek_cubic_mac/Projects/shavtzak/shavtzak_working_copy.xlsx',
    prompt = ''
  } = inputs;

  const artifacts = [];
  ctx.log('info', 'Starting Shavtzak Simple Filler — slot-by-slot interactive scheduling');

  // ============================================================================
  // PHASE 1: ANALYZE EXCEL AND DESIGN DATA MODEL
  // Parse the existing Excel schedule to understand the exact structure,
  // extract people/slots/tasks, and design a clean data model for the filler.
  // ============================================================================

  ctx.log('info', 'Phase 1: Analyze Excel structure and design data model');

  const analysisResult = await ctx.task(analyzeExcelTask, {
    projectDir,
    excelPath,
    prompt
  });

  artifacts.push('excel-analysis');

  // ============================================================================
  // PHASE 2: BUILD BACKEND — SLOT FILLER ENGINE
  // Create a Python module that:
  // - Reads the Excel file and extracts current assignments + empty slots
  // - Reads attendance CSV for people availability
  // - For each empty slot, computes available people (respecting constraints)
  // - Suggests best candidate based on fairness
  // - Writes assignment back to Excel preserving formatting
  // ============================================================================

  ctx.log('info', 'Phase 2: Build slot filler engine');

  const engineResult = await ctx.task(buildEngineTask, {
    projectDir,
    excelPath,
    analysisResult: 'See phase 1 output in journal'
  });

  artifacts.push('slot-filler-engine');

  // ============================================================================
  // PHASE 3: BUILD SIMPLE WEB UI
  // A minimal Flask page that shows:
  // - Current slot being filled (task name, time, date)
  // - All available people for this slot (with suggestion highlighted)
  // - Click to assign, then auto-advance to next empty slot
  // - Always show who's available + who's already assigned
  // - Hebrew RTL, clean simple layout
  // ============================================================================

  ctx.log('info', 'Phase 3: Build simple web UI');

  const uiResult = await ctx.task(buildSimpleUITask, {
    projectDir,
    excelPath
  });

  artifacts.push('simple-ui');

  // ============================================================================
  // PHASE 4: INTEGRATION — WIRE UP AND TEST
  // Connect engine to UI, start the server, verify it works end-to-end
  // with the actual Excel file.
  // ============================================================================

  ctx.log('info', 'Phase 4: Integration and wiring');

  const integrationResult = await ctx.task(integrationTask, {
    projectDir,
    excelPath
  });

  artifacts.push('integration');

  // ============================================================================
  // PHASE 5: UX VERIFICATION — HUMAN-LIKE AGENT
  // An agent acts as a user: opens the app, tries to fill slots,
  // checks if all data is visible, verifies the process is intuitive,
  // reports UX issues.
  // ============================================================================

  ctx.log('info', 'Phase 5: UX verification by simulated user');

  const uxResult = await ctx.task(uxVerificationTask, {
    projectDir,
    excelPath
  });

  artifacts.push('ux-verified');

  // ============================================================================
  // PHASE 6: FIX UX ISSUES (if any)
  // Address issues found by the UX verification agent.
  // ============================================================================

  if (uxResult && uxResult.issues && uxResult.issues.length > 0) {
    ctx.log('info', 'Phase 6: Fix UX issues');

    const fixResult = await ctx.task(fixUxIssuesTask, {
      projectDir,
      excelPath,
      issues: uxResult.issues
    });

    artifacts.push('ux-fixes');

    // Re-verify after fixes
    const reVerifyResult = await ctx.task(uxVerificationTask, {
      projectDir,
      excelPath
    });

    artifacts.push('ux-re-verified');
  }

  return {
    success: true,
    artifacts,
    summary: 'Simple slot-by-slot schedule filler built and UX-verified'
  };
}

// ============================================================================
// TASK DEFINITIONS
// ============================================================================

const analyzeExcelTask = defineTask('analyze-excel', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Analyze Excel schedule structure',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Data analyst for IDF duty schedule Excel files',
      task: `Analyze the Excel file at ${args.excelPath} and the attendance CSV at ${args.projectDir}/uploads/attendance.csv and the requirements YAML at ${args.projectDir}/config/requirements.yaml.

Your job:
1. Read the Excel file with openpyxl and map out the EXACT structure:
   - How days are laid out (row ranges per day, header rows, hour rows)
   - Which columns map to which tasks (חמל, סיור, כיתת כוננות, שג, מערבית)
   - How merged cells work (8h blocks for חמל/סיור/כוננות, 2h blocks for שג/מערבית)
   - Which cells are already filled vs empty
   - Cell formatting (colors, borders, fonts)

2. Read the attendance CSV to get the full people list with teams and roles.

3. Read the requirements YAML for task definitions and constraints.

4. Write a structured analysis to ${args.projectDir}/simple_filler/excel_analysis.json containing:
   - day_sections: array of {day_label, header_row, hours_start_row, hours_end_row}
   - task_columns: mapping of task name to column letter
   - slot_types: which tasks use 8h blocks vs 2h blocks
   - people: array of {name, team, role, availability_by_date}
   - existing_assignments: what's already filled in
   - empty_slots: list of {day, hour, task, cell_ref} that need filling

Create the simple_filler directory first: mkdir -p ${args.projectDir}/simple_filler`,
      context: {
        excelPath: args.excelPath,
        projectDir: args.projectDir
      },
      instructions: [
        'Use Python with openpyxl to read the Excel',
        'Handle merged cells correctly — check MergedCells ranges',
        'Map the exact row/col for every slot that needs filling',
        'Output must be a valid JSON file at simple_filler/excel_analysis.json',
        'Be precise about cell coordinates — the UI will use these to write back'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const buildEngineTask = defineTask('build-engine', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Build slot filler engine',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Python backend developer building a schedule slot filler',
      task: `Build the slot filler engine at ${args.projectDir}/simple_filler/filler_engine.py.

Read the Excel analysis from ${args.projectDir}/simple_filler/excel_analysis.json first to understand the structure.

The engine must provide these functions:

1. load_schedule(excel_path) -> dict
   - Reads the Excel file and returns current state
   - Returns: {days: [{label, slots: [{hour, task, assigned_to, cell_ref, block_type}]}]}

2. get_next_empty_slot(schedule) -> slot or None
   - Returns the next unfilled slot in chronological order
   - Processes slots in task priority order: חמל → סיור → כיתת_כוננות → שג → מערבית
   - For 8h blocks: only returns one slot per block (the start hour)

3. get_available_people(schedule, slot, people, constraints) -> list
   - Given a slot, returns ALL people who CAN be assigned (not just suggestions)
   - Filters: availability for that date, not already assigned in overlapping time, rest gap respected, team/role eligibility
   - Returns list sorted by: suggested first (fairness-based), then alphabetical
   - Each entry: {name, team, role, is_suggested, reason, task_count, last_assignment}

4. assign_person(excel_path, slot, person_name) -> bool
   - Writes the assignment to the Excel file at the correct cell
   - Preserves all formatting (colors, borders, merged cells)
   - For multi-person slots (סיור=3, כוננות=4), appends with newline separator

5. get_schedule_summary(schedule) -> dict
   - Returns per-person task counts, unfilled slots count, fairness metrics

Also read attendance from ${args.projectDir}/uploads/attendance.csv and requirements from ${args.projectDir}/config/requirements.yaml.`,
      context: {
        projectDir: args.projectDir,
        excelPath: args.excelPath
      },
      instructions: [
        'Read excel_analysis.json FIRST to understand cell layout',
        'Use openpyxl with data_only=False to preserve formulas/formatting',
        'Handle merged cells carefully when writing',
        'For multi-person slots (סיור needs 3, כוננות needs 4), track partial fill',
        'Constraint checking must match the requirements.yaml rules',
        'Include proper Hebrew string handling',
        'Write clean, well-structured Python code',
        'Test each function works by running a quick validation at the end'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const buildSimpleUITask = defineTask('build-simple-ui', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Build simple web UI for slot filling',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Fullstack developer building a minimal Flask scheduling UI',
      task: `Build a VERY SIMPLE web UI for interactive slot-by-slot schedule filling.

Create ${args.projectDir}/simple_filler/app.py — a standalone Flask app (separate from the main app.py).

The UI requirements are MINIMAL — the user explicitly said "too complex UI, I don't want that":

1. SINGLE PAGE layout showing:
   - Top: Current slot info (day, time range, task name) in a clear header
   - Middle: Available people grid — ALL available people shown as clickable buttons/cards
     - Each card shows: name, team, task count so far
     - Suggested person highlighted (green border or similar)
     - Unavailable people shown grayed out (so user sees full roster)
   - Bottom: Assignment log — who was assigned to what (scrollable)

2. FLOW:
   - Page loads → shows first empty slot → shows available people
   - User clicks a person → assignment is made → page auto-advances to next slot
   - If slot needs multiple people (סיור=3, כוננות=4), stay on same slot until filled
   - "Skip" button to leave slot empty and move on
   - "Undo" button to reverse last assignment
   - "Export" button to download the filled Excel

3. DESIGN:
   - Hebrew RTL throughout
   - Clean, card-based layout
   - Big clickable areas (mobile-friendly)
   - Color coding by task type (use block_colors from requirements.yaml)
   - Show fairness stats per person (total assignments, night count)

4. API endpoints:
   - GET / — the single page
   - GET /api/current-slot — current empty slot + available people
   - POST /api/assign — assign person to current slot
   - POST /api/skip — skip current slot
   - POST /api/undo — undo last assignment
   - GET /api/summary — schedule summary/stats
   - GET /api/export — download filled Excel

Import and use the engine from filler_engine.py for all logic.
The app should run on port 5001 (to not conflict with main app on 5000).

IMPORTANT: Add cache busting to all static files (use ?v=timestamp query params).`,
      context: {
        projectDir: args.projectDir,
        excelPath: args.excelPath
      },
      instructions: [
        'Keep the UI dead simple — one page, big buttons, clear info',
        'Use inline CSS or a single <style> block — no external CSS frameworks',
        'Hebrew RTL: set dir="rtl" on html and use proper Hebrew text',
        'Show ALL people always, highlight available ones, gray out unavailable',
        'The suggested person should be clearly marked but not auto-assigned',
        'Include a simple progress bar (X of Y slots filled)',
        'Cache bust all static resources with ?v=timestamp',
        'Run on port 5001'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const integrationTask = defineTask('integration', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Wire up and test integration',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Integration engineer verifying the schedule filler works end-to-end',
      task: `Wire up and test the simple schedule filler at ${args.projectDir}/simple_filler/.

Steps:
1. Read all the files in simple_filler/ to understand what was built
2. Make sure filler_engine.py imports work correctly
3. Make sure app.py correctly imports and uses filler_engine
4. Start the Flask app on port 5001 and verify it loads
5. Test the API endpoints:
   - GET /api/current-slot should return the first empty slot with available people
   - POST /api/assign should write to Excel correctly
   - POST /api/undo should reverse the assignment
   - GET /api/summary should show stats
6. Fix any import errors, path issues, or bugs found
7. Make sure the Excel file is being read/written correctly

The Excel working copy is at: ${args.excelPath}
The attendance CSV is at: ${args.projectDir}/uploads/attendance.csv
The requirements YAML is at: ${args.projectDir}/config/requirements.yaml

Also create a simple run script: ${args.projectDir}/simple_filler/run.sh that:
- Activates the venv if it exists
- Installs requirements
- Starts the app on port 5001`,
      context: {
        projectDir: args.projectDir,
        excelPath: args.excelPath
      },
      instructions: [
        'Read all files first before making changes',
        'Fix bugs in-place, do not rewrite from scratch',
        'Test with actual data from the Excel file',
        'Make sure Hebrew text displays correctly',
        'Verify the Excel write preserves formatting',
        'Kill any existing process on port 5001 before starting'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const uxVerificationTask = defineTask('ux-verification', (args, taskCtx) => ({
  kind: 'agent',
  title: 'UX verification — simulate user filling schedule',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'UX tester simulating a real user filling an IDF duty schedule',
      task: `You are a human-like tester. Your job is to use the simple schedule filler app and verify it is intuitive and complete.

The app runs at http://localhost:5001. Start it first if not running:
cd ${args.projectDir}/simple_filler && python app.py &

Then use Playwright MCP tools to:

1. OPEN the app in browser and take a screenshot
2. CHECK first impressions:
   - Is it clear what slot we're filling? (day, time, task)
   - Can I see ALL available people clearly?
   - Is the suggested person highlighted?
   - Is the layout clean and not cluttered?
   - Is Hebrew text readable and RTL correct?

3. TRY TO FILL 3-5 slots:
   - Click on a person to assign them
   - Does it auto-advance to next slot?
   - Is the assignment log updating?
   - Does the progress bar move?

4. TEST EDGE CASES:
   - Try to assign for a multi-person slot (סיור needs 3 people)
   - Use the skip button
   - Use the undo button
   - Check if constraints are being respected

5. VERIFY DATA QUALITY:
   - Are person names correct (Hebrew)?
   - Are team assignments correct?
   - Are task counts updating?
   - Does the fairness info make sense?

6. REPORT:
   Return a structured report:
   {
     "overall_score": 1-10,
     "first_impression": "description",
     "issues": [{"severity": "high|medium|low", "description": "...", "suggestion": "..."}],
     "what_works_well": ["..."],
     "missing_features": ["..."],
     "screenshots": ["paths to screenshots taken"]
   }`,
      context: {
        projectDir: args.projectDir,
        appUrl: 'http://localhost:5001'
      },
      instructions: [
        'Use Playwright MCP browser tools to interact with the app',
        'Take screenshots at key moments',
        'Think like a real user — an IDF officer filling a schedule under time pressure',
        'Focus on: Is the data I need visible? Is the flow intuitive? Can I fill quickly?',
        'Report issues with specific suggestions for improvement',
        'Be honest — if something is confusing, say so'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));

const fixUxIssuesTask = defineTask('fix-ux-issues', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Fix UX issues found during verification',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Frontend developer fixing UX issues in a scheduling app',
      task: `Fix the UX issues found during verification of the simple schedule filler at ${args.projectDir}/simple_filler/.

Issues to fix:
${JSON.stringify(args.issues || [], null, 2)}

For each issue:
1. Read the relevant file
2. Make the fix
3. Verify the fix works

After all fixes, restart the app and verify it still works correctly.
Make sure cache busting is in place so browser shows latest changes.`,
      context: {
        projectDir: args.projectDir,
        issues: args.issues
      },
      instructions: [
        'Fix each issue in-place',
        'Keep changes minimal — fix the issue, nothing else',
        'Test after each fix',
        'Update cache bust version numbers'
      ],
      outputFormat: 'JSON'
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/output.json`
  }
}));
