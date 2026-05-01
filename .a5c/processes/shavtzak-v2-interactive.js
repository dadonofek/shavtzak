/**
 * @process shavtzak-v2-interactive
 * @description Enhance the shavtzak app with HTML attendance parsing, previous-schedule import,
 * incremental day-forward planning, and interactive slot assignment UI.
 * @inputs { projectDir: string, prompt: string }
 * @outputs { success: boolean, artifacts: array }
 */

import { defineTask } from '@a5c-ai/babysitter-sdk';

export async function process(inputs, ctx) {
  const {
    projectDir = '/Users/ofek_cubic_mac/Projects/shavtzak',
    prompt = ''
  } = inputs;

  const startTime = ctx.now();
  const artifacts = [];

  ctx.log('info', 'Starting Shavtzak V2 — Interactive Features');

  // ============================================================================
  // PHASE 1: HTML ATTENDANCE PARSER
  // Parse the IDF attendance HTML format (פלגה א.html) into Person objects.
  // Handles Hebrew status codes: פ=present, א=leave, ח=holiday, ש=Shabbat
  // Configurable company availability cutoff times.
  // ============================================================================

  ctx.log('info', 'Phase 1: HTML Attendance Parser');

  const htmlParser = await ctx.task(htmlParserTask, {
    projectDir,
    prompt
  });

  artifacts.push('html-parser');

  // ============================================================================
  // PHASE 2: HTML PARSER VERIFICATION
  // Test the HTML parser with the real פלגה א.html file and verify output.
  // ============================================================================

  ctx.log('info', 'Phase 2: Verify HTML Parser');

  const parserVerification = await ctx.task(htmlParserVerifyTask, {
    projectDir
  });

  artifacts.push('html-parser-verified');

  // ============================================================================
  // PHASE 3: PREVIOUS SCHEDULE IMPORT
  // Load an existing shavtzak Excel file and reconstruct Assignment objects,
  // so we can continue planning from where the previous schedule ended.
  // ============================================================================

  ctx.log('info', 'Phase 3: Previous Schedule Import');

  const prevImport = await ctx.task(prevScheduleImportTask, {
    projectDir
  });

  artifacts.push('prev-schedule-import');

  // ============================================================================
  // PHASE 4: INCREMENTAL DAY-FORWARD SCHEDULING
  // Modify the scheduler to accept a base schedule and plan one day forward,
  // carrying over fairness counters and rest constraints from the previous schedule.
  // ============================================================================

  ctx.log('info', 'Phase 4: Incremental Day-Forward Scheduling');

  const incrementalScheduler = await ctx.task(incrementalSchedulerTask, {
    projectDir
  });

  artifacts.push('incremental-scheduler');

  // ============================================================================
  // PHASE 5: INCREMENTAL SCHEDULER VERIFICATION
  // Test incremental scheduling with the reference Excel → plan one day forward.
  // ============================================================================

  ctx.log('info', 'Phase 5: Verify Incremental Scheduler');

  const incrementalVerification = await ctx.task(incrementalSchedulerVerifyTask, {
    projectDir
  });

  artifacts.push('incremental-scheduler-verified');

  // ============================================================================
  // PHASE 6: INTERACTIVE SLOT ASSIGNMENT API
  // Add API endpoints for interactive scheduling:
  //   - GET /api/interactive/slots - List unfilled slots for the next day
  //   - GET /api/interactive/candidates?slot=X&task=Y - Get scored candidates
  //   - POST /api/interactive/assign - Manually assign a person to a slot
  //   - POST /api/interactive/unassign - Remove an assignment
  //   - POST /api/interactive/auto-fill - Auto-fill remaining slots
  // ============================================================================

  ctx.log('info', 'Phase 6: Interactive Slot Assignment API');

  const interactiveApi = await ctx.task(interactiveApiTask, {
    projectDir
  });

  artifacts.push('interactive-api');

  // ============================================================================
  // PHASE 7: INTERACTIVE UI
  // Build the interactive scheduling UI:
  //   - Slot-by-slot view: click a slot, see ranked candidates with scores
  //   - Drag-and-drop or click-to-assign
  //   - Visual feedback: green=assigned, yellow=partial, red=unfilled
  //   - Score breakdown: total hours, night count, rest gap
  //   - Undo/redo for assignments
  // ============================================================================

  ctx.log('info', 'Phase 7: Interactive Scheduling UI');

  const interactiveUi = await ctx.task(interactiveUiTask, {
    projectDir
  });

  artifacts.push('interactive-ui');

  // ============================================================================
  // PHASE 8: BACKEND INTEGRATION - Wire all pieces together
  // Update app.py with new routes for HTML upload, previous schedule import,
  // incremental generation, and interactive mode.
  // ============================================================================

  ctx.log('info', 'Phase 8: Backend Integration');

  const backendIntegration = await ctx.task(backendIntegrationTask, {
    projectDir
  });

  artifacts.push('backend-integration');

  // ============================================================================
  // PHASE 9: END-TO-END TESTING
  // Full pipeline test: HTML input → parse → import prev schedule → generate
  // incremental day → interactive assignment → export Excel.
  // Test with Playwright or curl. Fix all bugs.
  // ============================================================================

  ctx.log('info', 'Phase 9: End-to-End Testing');

  const e2eTest = await ctx.task(e2eTestTask, {
    projectDir
  });

  artifacts.push('e2e-tested');

  // ============================================================================
  // PHASE 10: INTERACTIVE TESTING & POLISH
  // Actually use the app as a user: start server, open browser, test all
  // interactive features, fix issues, polish UI.
  // ============================================================================

  ctx.log('info', 'Phase 10: Interactive Testing & Polish');

  const interactiveTest = await ctx.task(interactiveTestPolishTask, {
    projectDir
  });

  artifacts.push('interactive-tested');

  const endTime = ctx.now();

  return {
    success: true,
    artifacts,
    duration: endTime - startTime,
    metadata: {
      processId: 'shavtzak-v2-interactive',
      timestamp: startTime
    }
  };
}

// ============================================================================
// TASK DEFINITIONS
// ============================================================================

export const htmlParserTask = defineTask('html-parser', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 1: HTML Attendance Parser',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Python backend developer specializing in data parsing',
      task: `Create an HTML attendance parser for the שבצק app at ${args.projectDir}.

CONTEXT:
The IDF attendance system exports HTML files (one per פלגה/company). The file is at:
${args.projectDir}/uploads/attendance_input.html

Read that file first to understand the exact HTML structure.

The HTML table has these columns:
- מס״ד (index), פלגה (company), צוות (team), מס אישי (ID), שם משפחה (last name),
  שם פרטי (first name), מיקום (location)
- Then metadata columns: סטטוס התייצבות, מסופח, תאריך התחלה, תאריך סיום, etc.
- Then daily columns with dates in DD/MM/YYYY format
- Daily values: פ=present/available, א=leave (אפטר), ח=holiday/vacation, ש=Shabbat, empty=N/A

REQUIREMENTS:
1. Create engine/html_parser.py with function: parse_html_attendance(html_path, company_configs=None) -> list[Person]
2. company_configs is a dict like: {"פלגה א": {"available_until": "12:00"}, "פלגה ב": {"available_until": None}}
   - If a company has available_until set, mark that person as available only up to that hour
   - This maps to a new Person field: available_until_hour (optional int)
3. Parse the real HTML table structure (BeautifulSoup)
4. Map Hebrew statuses: פ → available, everything else → not available for that day
5. Only include people with סטטוס התייצבות == "התייצב" (actually showed up)
6. Extract: full name (שם פרטי + שם משפחה), team (צוות), qualifications (הסמכות + פקלים columns)
7. Handle multiple HTML files (one per company)
8. Add beautifulsoup4 to requirements.txt
9. Write unit tests in tests/test_html_parser.py

IMPORTANT: Read the actual HTML file first to get the exact table structure right.
Also read the existing engine/parser.py and engine/models.py to understand the Person model.
You may need to add available_until_hour to the Person model.`,
      instructions: [
        'Read the HTML attendance file to understand exact structure',
        'Read existing engine/models.py and engine/parser.py',
        'Add available_until_hour field to Person dataclass if needed',
        'Create engine/html_parser.py with robust HTML parsing',
        'Add beautifulsoup4 to requirements.txt',
        'Map Hebrew attendance status codes correctly',
        'Handle the date columns (DD/MM/YYYY format)',
        'Support configurable company availability cutoff times',
        'Write tests that parse the real HTML file',
        'Return summary of parser capabilities'
      ],
      outputFormat: 'JSON with parser capabilities summary'
    },
    outputSchema: {
      type: 'object',
      required: ['filesCreated', 'peopleCount'],
      properties: {
        filesCreated: { type: 'array', items: { type: 'string' } },
        peopleCount: { type: 'number' }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const htmlParserVerifyTask = defineTask('html-parser-verify', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 2: Verify HTML Parser',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'QA engineer testing a parser',
      task: `Verify the HTML attendance parser at ${args.projectDir}.

1. Run the parser on the real HTML file at uploads/attendance_input.html
2. Check that it correctly parses all people with status "התייצב"
3. Check that dates are parsed correctly from DD/MM/YYYY format
4. Check that פ marks are correctly translated to availability
5. Check company availability cutoff configuration works
6. Run the tests: python -m pytest tests/test_html_parser.py -v
7. Fix any bugs found

Use the project's venv: source ${args.projectDir}/.venv/bin/activate`,
      instructions: [
        'Activate the venv and install any new dependencies',
        'Run the HTML parser test suite',
        'Test with the real HTML file',
        'Verify the output matches expected people and dates',
        'Fix any parsing bugs',
        'Return test results'
      ],
      outputFormat: 'JSON with test results'
    },
    outputSchema: {
      type: 'object',
      required: ['passed', 'peopleFound'],
      properties: {
        passed: { type: 'boolean' },
        peopleFound: { type: 'number' },
        issuesFixed: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const prevScheduleImportTask = defineTask('prev-schedule-import', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 3: Previous Schedule Import',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Python developer working with openpyxl',
      task: `Create a previous schedule importer for the שבצק app at ${args.projectDir}.

CONTEXT:
The reference manual shavtzak is at: ${args.projectDir}/uploads/reference_shavtzak.xlsx
Read it first to understand the exact Excel structure.

The Excel format per day is:
- Row 1: Date (e.g., "29.4")
- Row 2: Headers (שעה, חמל, סיור, כיתת כוננות, שג, מערבית)
- Rows 3-26: 24 hours (06:00 through 05:00)
- Row 27: Empty separator
- 8h tasks have merged cells spanning 8 rows with newline-separated names
- 2h tasks have merged cells spanning 2 rows with single names
- Each day = 27 rows, multiple days in sequence

REQUIREMENTS:
1. Create engine/schedule_importer.py with function: import_schedule_from_excel(xlsx_path, people_list) -> Schedule
2. Parse the Excel and reconstruct Assignment objects
3. Match names from Excel to Person objects (fuzzy matching for Hebrew names)
4. Calculate per-person fairness counters from the imported schedule (total assignments, night count)
5. Return a Schedule object that can be used as a base for incremental scheduling
6. Handle edge cases: empty cells, missing people, merged cell parsing

Read the existing engine/models.py and engine/exporter.py to understand the data model.
Also read the reference Excel to understand the exact structure.`,
      instructions: [
        'Read the reference Excel file to understand exact structure',
        'Read engine/models.py and engine/exporter.py for data model context',
        'Create engine/schedule_importer.py',
        'Parse merged cells correctly (openpyxl merged_cells handling)',
        'Match Hebrew names between Excel and Person objects',
        'Calculate cumulative fairness counters',
        'Write tests in tests/test_importer.py',
        'Return summary'
      ],
      outputFormat: 'JSON with import capabilities'
    },
    outputSchema: {
      type: 'object',
      required: ['filesCreated'],
      properties: {
        filesCreated: { type: 'array', items: { type: 'string' } },
        daysImported: { type: 'number' },
        assignmentsImported: { type: 'number' }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const incrementalSchedulerTask = defineTask('incremental-scheduler', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 4: Incremental Day-Forward Scheduling',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Algorithm engineer specializing in constraint satisfaction',
      task: `Modify the scheduling engine at ${args.projectDir} to support incremental day-forward scheduling.

CONTEXT:
Currently the scheduler generates a fresh schedule from scratch. We need it to:
1. Accept an existing Schedule as a base (from import)
2. Plan only one additional day forward
3. Carry over fairness counters (total assignments, night count) from the base
4. Respect rest constraints relative to the last day of the base schedule
5. Return a combined schedule (base + new day)

REQUIREMENTS:
1. Add a method to Scheduler: generate_next_day(base_schedule, target_date) -> Schedule
2. Initialize fairness counters from the base schedule's assignments
3. Check rest constraints against the base schedule's last-day assignments
4. The returned Schedule includes all base assignments PLUS new day assignments
5. Keep the existing generate() method working as before
6. Add a standalone function: generate_incremental(people, config, base_schedule, target_date) -> Schedule

Read engine/scheduler.py, engine/models.py, and engine/schedule_importer.py.`,
      instructions: [
        'Read all existing engine files',
        'Add generate_next_day method to Scheduler class',
        'Initialize counters from base schedule',
        'Handle rest constraint checking against base schedule tail',
        'Add generate_incremental standalone function',
        'Write tests in tests/test_incremental.py',
        'Make sure existing tests still pass',
        'Return summary of changes'
      ],
      outputFormat: 'JSON with changes summary'
    },
    outputSchema: {
      type: 'object',
      required: ['methodsAdded'],
      properties: {
        methodsAdded: { type: 'array', items: { type: 'string' } },
        testsAdded: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const incrementalSchedulerVerifyTask = defineTask('incremental-verify', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 5: Verify Incremental Scheduler',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'QA engineer testing scheduling algorithms',
      task: `Test the incremental scheduler at ${args.projectDir}.

Pipeline test:
1. Import the reference schedule from uploads/reference_shavtzak.xlsx
2. Parse attendance from uploads/attendance_input.html
3. Use generate_incremental to plan one day forward from the imported schedule
4. Validate: no conflicts, rest constraints respected, fairness carried over
5. Export the combined schedule to Excel and verify it looks correct
6. Run all tests: python -m pytest tests/ -v
7. Fix any bugs

Use the project's venv: source ${args.projectDir}/.venv/bin/activate`,
      instructions: [
        'Activate venv, install dependencies',
        'Run the full incremental pipeline',
        'Verify constraints are satisfied',
        'Run all test suites',
        'Fix any bugs found',
        'Return test results'
      ],
      outputFormat: 'JSON with test results'
    },
    outputSchema: {
      type: 'object',
      required: ['passed'],
      properties: {
        passed: { type: 'boolean' },
        issuesFixed: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const interactiveApiTask = defineTask('interactive-api', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 6: Interactive Slot Assignment API',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Flask API developer',
      task: `Build the interactive slot assignment API at ${args.projectDir}.

CONTEXT:
The scheduler currently auto-fills everything. We need interactive mode where the user
can see unfilled slots, view scored candidates for each slot, and manually assign people.

REQUIREMENTS:
Create engine/interactive.py with class InteractiveScheduler:
1. __init__(self, people, config, base_schedule=None): Initialize with optional base schedule
2. get_unfilled_slots(target_date) -> list of {task, slot, needed, assigned}
3. get_candidates(task_key, slot, schedule) -> list of {person, score, reasons, disqualified}
   - Returns ALL eligible people ranked by score
   - For disqualified people, include the reason (overlap, no rest, wrong team, etc.)
   - Score breakdown: total_hours, night_count, rest_gap, same_team_bonus
4. assign(person_name, task_key, slot) -> Assignment
5. unassign(person_name, task_key, slot) -> bool
6. auto_fill_remaining(target_date) -> list[Assignment] (auto-fill unfilled slots)
7. get_schedule() -> Schedule (current state)

Then create Flask routes in a new blueprint or directly in app.py:
- GET /api/interactive/slots?date=YYYY-MM-DD - Unfilled slots for a date
- GET /api/interactive/candidates?task=X&date=YYYY-MM-DD&start_hour=H - Scored candidates
- POST /api/interactive/assign {person, task, date, start_hour} - Manual assignment
- POST /api/interactive/unassign {person, task, date, start_hour} - Remove assignment
- POST /api/interactive/auto-fill {date} - Auto-fill remaining slots
- GET /api/interactive/score-breakdown?person=X - Person's current load

Read engine/scheduler.py to reuse the scoring and filtering logic.`,
      instructions: [
        'Read existing engine files (scheduler, models, etc.)',
        'Create engine/interactive.py with InteractiveScheduler class',
        'Reuse scoring/filtering logic from Scheduler',
        'Add Flask API routes for interactive mode',
        'Include detailed score breakdowns in candidate responses',
        'Show disqualification reasons for ineligible candidates',
        'Write tests in tests/test_interactive.py',
        'Return summary of API endpoints'
      ],
      outputFormat: 'JSON with API endpoints'
    },
    outputSchema: {
      type: 'object',
      required: ['endpoints', 'filesCreated'],
      properties: {
        endpoints: { type: 'array', items: { type: 'string' } },
        filesCreated: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const interactiveUiTask = defineTask('interactive-ui', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 7: Interactive Scheduling UI',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Frontend developer building interactive UIs with vanilla JS',
      task: `Build the interactive scheduling UI at ${args.projectDir}.

CONTEXT:
We have API endpoints for interactive scheduling. Build a UI page where the user can:
1. See the schedule grid for one day (tasks as columns, hours as rows)
2. Click on any unfilled slot to see ranked candidates
3. See candidate scores with breakdown (total hours, night count, rest gap)
4. Click a candidate to assign them
5. Click an assigned person to unassign them
6. Button to auto-fill remaining slots
7. Visual status: green=filled, yellow=partially filled, red=empty
8. Score heatmap on candidates (best=green, worst=red)

REQUIREMENTS:
1. Create templates/interactive.html - Interactive scheduling page
2. Create static/interactive.js - All interactive logic
3. Add route GET /interactive to app.py to serve the page
4. The page should load previous schedule + attendance, then show the next day
5. Candidate panel slides in from the right when a slot is clicked
6. Hebrew RTL, clean military-style UI consistent with existing style.css
7. Show person details: name, team, total hours so far, night count, last rest gap
8. Keyboard shortcuts: Enter to assign highlighted candidate, Esc to close panel

IMPORTANT: Keep it vanilla HTML/CSS/JS. No frameworks. Match existing style.css patterns.
Read the existing templates and static files first.`,
      instructions: [
        'Read existing templates (index.html, base.html) and static files',
        'Read the interactive API endpoints to understand data format',
        'Create templates/interactive.html extending base.html',
        'Create static/interactive.js with all client-side logic',
        'Update static/style.css with interactive mode styles',
        'Add GET /interactive route to app.py',
        'Implement slot click → candidate panel → assign flow',
        'Add visual status indicators and score heatmap',
        'Make it RTL and Hebrew throughout',
        'Return summary of UI components'
      ],
      outputFormat: 'JSON with UI components'
    },
    outputSchema: {
      type: 'object',
      required: ['filesCreated', 'features'],
      properties: {
        filesCreated: { type: 'array', items: { type: 'string' } },
        features: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const backendIntegrationTask = defineTask('backend-integration', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 8: Backend Integration',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Full-stack developer doing integration work',
      task: `Integrate all new features into the שבצק app at ${args.projectDir}.

Wire together:
1. HTML attendance upload: POST /upload/html-attendance accepts multiple HTML files
   - Parse with html_parser.parse_html_attendance
   - Support company_configs parameter for availability cutoffs
   - Store parsed people in memory

2. Previous schedule import: POST /upload/previous-schedule accepts Excel file
   - Parse with schedule_importer.import_schedule_from_excel
   - Store imported schedule as base

3. Incremental generation: POST /generate/incremental
   - Takes target_date parameter
   - Uses imported base schedule + parsed people
   - Generates one day forward
   - Stores result

4. Interactive mode entry: GET /interactive
   - If base schedule + people are loaded, show interactive page for next day
   - Otherwise redirect to upload page

5. Update the main index.html:
   - Add "Upload HTML Attendance" section alongside existing CSV upload
   - Add "Import Previous Schedule" section
   - Add "Interactive Mode" button that goes to /interactive
   - Show status: what's loaded (attendance source, previous schedule, current schedule)

Read all existing files first: app.py, templates/, engine/*.py`,
      instructions: [
        'Read all existing files',
        'Add new routes to app.py for HTML upload and schedule import',
        'Update index.html template with new upload sections',
        'Wire the incremental generation route',
        'Add navigation between main page and interactive page',
        'Handle state management (what is loaded, what is not)',
        'Add proper error handling for each new route',
        'Test that existing routes still work',
        'Return summary of integration'
      ],
      outputFormat: 'JSON with integration summary'
    },
    outputSchema: {
      type: 'object',
      required: ['routesAdded', 'templatesUpdated'],
      properties: {
        routesAdded: { type: 'array', items: { type: 'string' } },
        templatesUpdated: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const e2eTestTask = defineTask('e2e-test', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 9: End-to-End Testing',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'QA engineer doing end-to-end testing',
      task: `Run full end-to-end tests of the שבצק V2 app at ${args.projectDir}.

TEST PIPELINE:
1. Start Flask server (source .venv/bin/activate && python app.py)
2. Upload HTML attendance file via POST /upload/html-attendance
3. Upload previous schedule Excel via POST /upload/previous-schedule
4. Generate incremental schedule via POST /generate/incremental
5. Verify schedule JSON via GET /api/schedule
6. Test interactive API:
   a. GET /api/interactive/slots - verify unfilled slots exist
   b. GET /api/interactive/candidates - verify scored candidates
   c. POST /api/interactive/assign - assign a person
   d. Verify assignment appears in schedule
   e. POST /api/interactive/unassign - remove assignment
   f. POST /api/interactive/auto-fill - auto-fill remaining
7. Export to Excel and verify file has content
8. Run all unit tests: python -m pytest tests/ -v

Fix ALL bugs found. Do not stop until the full pipeline works.

Use the project's venv: source ${args.projectDir}/.venv/bin/activate`,
      instructions: [
        'Activate venv and install all dependencies',
        'Start the Flask server',
        'Test HTML attendance upload with the real file',
        'Test previous schedule import with reference Excel',
        'Test incremental generation',
        'Test all interactive API endpoints',
        'Test Excel export',
        'Run full test suite',
        'Fix all bugs until everything passes',
        'Stop the Flask server',
        'Return comprehensive test results'
      ],
      outputFormat: 'JSON with test results'
    },
    outputSchema: {
      type: 'object',
      required: ['allPassed'],
      properties: {
        allPassed: { type: 'boolean' },
        testsRun: { type: 'number' },
        testsPassed: { type: 'number' },
        bugsFixed: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const interactiveTestPolishTask = defineTask('interactive-test-polish', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 10: Interactive Testing & Polish',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'QA engineer and UX tester',
      task: `Test the שבצק V2 app interactively and polish at ${args.projectDir}.

Do a thorough manual-style test of the entire app using Playwright or curl:
1. Start the server
2. Navigate to the main page
3. Upload the HTML attendance file (test with company config: פלגה א available until 12:00)
4. Upload the reference previous schedule Excel
5. Go to interactive mode
6. Test the interactive slot assignment:
   a. Click on unfilled slots and verify candidate list appears
   b. Check score breakdowns make sense (person with fewer hours scores higher)
   c. Assign several people manually
   d. Verify they appear in the schedule
   e. Unassign one person and verify removal
   f. Auto-fill remaining slots
   g. Export to Excel and verify the output

7. Polish:
   - Fix any UI glitches (RTL issues, alignment, colors)
   - Fix any API errors or edge cases
   - Make sure error messages are helpful
   - Ensure the flow is smooth: upload → import → interactive → export

8. Run final test suite: python -m pytest tests/ -v

Do NOT stop until all features work correctly.
Use venv: source ${args.projectDir}/.venv/bin/activate`,
      instructions: [
        'Start the Flask server',
        'Test the full user flow from upload to export',
        'Test interactive mode thoroughly',
        'Fix any UI issues found',
        'Fix any backend bugs',
        'Verify RTL and Hebrew rendering',
        'Run final test suite',
        'Polish rough edges',
        'Return comprehensive results'
      ],
      outputFormat: 'JSON with final test results'
    },
    outputSchema: {
      type: 'object',
      required: ['allWorking'],
      properties: {
        allWorking: { type: 'boolean' },
        issuesFixed: { type: 'array', items: { type: 'string' } },
        featuresVerified: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));
