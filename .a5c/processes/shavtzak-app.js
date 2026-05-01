/**
 * @process shavtzak-app
 * @description Build a military duty schedule (שבצק) web application with Python Flask backend,
 * simple HTML/JS dashboard, CSV-based attendance input, YAML-based requirements config,
 * conflict-free constraint-based scheduling engine, and per-person timeline dashboard.
 * @inputs { projectDir: string, referenceDir: string, prompt: string }
 * @outputs { success: boolean, artifacts: array }
 *
 * @skill fullstack-architect specializations/web-development/agents/fullstack-architect/AGENT.md
 * @agent environment-setup specializations/web-development/agents/environment-setup/AGENT.md
 */

import { defineTask } from '@a5c-ai/babysitter-sdk';

export async function process(inputs, ctx) {
  const {
    projectDir = '/Users/ofek_cubic_mac/Projects/shavtzak',
    referenceDir = '/Users/ofek_cubic_mac/Library/Mobile Documents/com~apple~CloudDocs/מילואים/עזה 5000',
    prompt = ''
  } = inputs;

  const startTime = ctx.now();
  const artifacts = [];

  ctx.log('info', 'Starting Shavtzak App Development');

  // ============================================================================
  // PHASE 1: RESEARCH & ARCHITECTURE
  // ============================================================================

  ctx.log('info', 'Phase 1: Research reference files and design architecture');

  const architecture = await ctx.task(architectureTask, {
    projectDir,
    referenceDir,
    prompt
  });

  artifacts.push('architecture-design');

  // ============================================================================
  // PHASE 2: PROJECT SCAFFOLDING
  // ============================================================================

  ctx.log('info', 'Phase 2: Scaffold project structure, configs, and dependencies');

  const scaffolding = await ctx.task(scaffoldingTask, {
    projectDir,
    referenceDir,
    architecture
  });

  artifacts.push('project-scaffold');

  // ============================================================================
  // PHASE 3: DATA MODELS & INPUT FORMATS
  // ============================================================================

  ctx.log('info', 'Phase 3: Define CSV attendance format, YAML requirements config, data models');

  const dataModels = await ctx.task(dataModelsTask, {
    projectDir,
    referenceDir,
    architecture
  });

  artifacts.push('data-models');

  // ============================================================================
  // PHASE 4: SCHEDULING ENGINE
  // ============================================================================

  ctx.log('info', 'Phase 4: Build the constraint-based scheduling engine');

  const engine = await ctx.task(schedulingEngineTask, {
    projectDir,
    referenceDir,
    dataModels
  });

  artifacts.push('scheduling-engine');

  // ============================================================================
  // PHASE 5: ENGINE VERIFICATION
  // ============================================================================

  ctx.log('info', 'Phase 5: Test scheduling engine with sample data');

  const engineVerification = await ctx.task(engineVerificationTask, {
    projectDir,
    referenceDir
  });

  artifacts.push('engine-tests');

  // ============================================================================
  // PHASE 6: FLASK API & BACKEND
  // ============================================================================

  ctx.log('info', 'Phase 6: Build Flask API endpoints');

  const backend = await ctx.task(backendTask, {
    projectDir,
    engine,
    dataModels
  });

  artifacts.push('flask-backend');

  // ============================================================================
  // PHASE 7: DASHBOARD UI
  // ============================================================================

  ctx.log('info', 'Phase 7: Build simple HTML/JS dashboard with per-person timeline');

  const dashboard = await ctx.task(dashboardTask, {
    projectDir,
    backend
  });

  artifacts.push('dashboard-ui');

  // ============================================================================
  // PHASE 8: INTEGRATION & E2E TEST
  // ============================================================================

  ctx.log('info', 'Phase 8: Integration test - run full pipeline end-to-end');

  const integration = await ctx.task(integrationTestTask, {
    projectDir,
    referenceDir
  });

  artifacts.push('integration-test');

  // ============================================================================
  // PHASE 9: POLISH & DOCUMENTATION
  // ============================================================================

  ctx.log('info', 'Phase 9: Polish, fix issues, add README');

  const polish = await ctx.task(polishTask, {
    projectDir,
    integration
  });

  artifacts.push('documentation');

  const endTime = ctx.now();

  return {
    success: true,
    artifacts,
    duration: endTime - startTime,
    metadata: {
      processId: 'shavtzak-app',
      timestamp: startTime
    }
  };
}

// ============================================================================
// TASK DEFINITIONS
// ============================================================================

export const architectureTask = defineTask('architecture-design', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 1: Research & Architecture Design',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Full-stack architect specializing in Python web applications',
      task: `Design the architecture for a military duty schedule (שבצק) web application.

CONTEXT:
- Reference personnel file at: ${args.referenceDir}/אנשים זמני.xlsx
- Reference schedule file at: ${args.referenceDir}/שבצק זמני.xlsx
- Project directory: ${args.projectDir}
- User prompt: ${args.prompt}

REQUIREMENTS:
1. Python Flask backend (lightweight, no heavy frameworks)
2. Simple HTML + vanilla JS + CSS frontend (NO React/Vue/Angular)
3. CSV input for attendance (people by teams, per day, who is present)
4. YAML config for requirements (task definitions, block sizes, people count, constraints)
5. Constraint-based scheduling engine (no person in 2 places at once)
6. Simple per-person dashboard showing their timeline with task assignments
7. Highlight exceptions (too little rest between tasks, overloaded, etc.)
8. Excel export of the schedule (like the reference file)
9. Hebrew RTL support in the UI

FIRST: Read the reference Excel files to understand the current data format and structure.
THEN: Design the architecture.`,
      instructions: [
        'Read the reference Excel files (אנשים זמני.xlsx and שבצק זמני.xlsx) using openpyxl to understand current structure',
        'Design the project folder structure',
        'Define the tech stack: Python 3, Flask, openpyxl, PyYAML, Jinja2 templates',
        'Design the CSV attendance format based on the reference people file',
        'Design the YAML requirements config format',
        'Design the scheduling algorithm (constraint-based, round-robin with exclusions)',
        'Design the dashboard layout: schedule table + per-person timeline',
        'Write the architecture to a DESIGN.md file in the project directory',
        'Return a JSON summary of the architecture decisions'
      ],
      outputFormat: 'JSON with architecture summary'
    },
    outputSchema: {
      type: 'object',
      required: ['stack', 'structure', 'formats'],
      properties: {
        stack: { type: 'object' },
        structure: { type: 'object' },
        formats: { type: 'object' }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const scaffoldingTask = defineTask('project-scaffold', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 2: Project Scaffolding',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Python developer setting up a Flask project',
      task: `Scaffold the שבצק project at ${args.projectDir}.

Read the DESIGN.md file first to understand the architecture.

Create the complete project structure with:
1. requirements.txt (flask, openpyxl, pyyaml, etc.)
2. app.py - Flask application entry point
3. templates/ - Jinja2 HTML templates (empty stubs for now)
4. static/ - CSS and JS files (empty stubs)
5. config/ - sample YAML config and CSV files
6. engine/ - scheduling engine package (__init__.py, scheduler.py, models.py)
7. tests/ - test directory
8. run.sh - script to install deps and start the server

Also create a sample attendance CSV and requirements YAML based on the reference data at ${args.referenceDir}.
Read the reference Excel files to create realistic sample data.`,
      instructions: [
        'Read DESIGN.md from the project directory',
        'Read reference files from the reference directory',
        'Create all directories and stub files',
        'Create requirements.txt with minimal dependencies',
        'Create sample config/attendance.csv based on the people file structure',
        'Create sample config/requirements.yaml with task definitions from the reference schedule',
        'Create run.sh to set up venv, install deps, and start Flask',
        'Make sure all Python files have proper imports and are valid Python',
        'Return list of all files created'
      ],
      outputFormat: 'JSON with files created'
    },
    outputSchema: {
      type: 'object',
      required: ['filesCreated'],
      properties: {
        filesCreated: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const dataModelsTask = defineTask('data-models', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 3: Data Models & Input Formats',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Python backend developer',
      task: `Implement data models and input parsing for the שבצק app at ${args.projectDir}.

Read the existing files (DESIGN.md, the config samples) and the reference files at ${args.referenceDir}.

Implement:
1. engine/models.py - Python dataclasses for Person, Team, Task, TimeBlock, Assignment, Schedule
2. engine/parsers.py - CSV attendance parser and YAML requirements parser
3. Finalize config/attendance.csv format - columns: name, team, day1_present, day2_present, ...
4. Finalize config/requirements.yaml format - task definitions with: name, block_duration_hours, people_count, team_pool, constraints
5. Add validation and clear error messages for bad input`,
      instructions: [
        'Read existing project files and reference data',
        'Implement clean Python dataclasses in engine/models.py',
        'Implement robust parsers with clear error messages',
        'Make the CSV and YAML formats well-documented with comments',
        'Include the actual people and tasks from the reference files as sample data',
        'Test that parsers work by importing and running them',
        'Return summary of models and formats'
      ],
      outputFormat: 'JSON with models defined'
    },
    outputSchema: {
      type: 'object',
      required: ['models', 'formats'],
      properties: {
        models: { type: 'array', items: { type: 'string' } },
        formats: { type: 'object' }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const schedulingEngineTask = defineTask('scheduling-engine', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 4: Scheduling Engine',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Algorithm engineer specializing in constraint satisfaction',
      task: `Implement the scheduling engine at ${args.projectDir}/engine/scheduler.py.

Read the existing code in engine/models.py and engine/parsers.py, plus the reference files at the reference directory mentioned in DESIGN.md.

The engine must:
1. Take parsed attendance and requirements as input
2. Assign people to tasks across all days and time blocks
3. Enforce hard constraints:
   - No person in more than 1 task at the same time
   - Task must use only people from specified team pool
   - Only present people can be assigned
4. Enforce soft constraints (best-effort):
   - Minimum rest time between tasks (configurable, e.g., 4 hours)
   - Spread tasks evenly across people (fairness)
   - Round-robin rotation
5. Detect and report violations/exceptions
6. Return a Schedule object with all assignments and any exceptions

Use a greedy round-robin approach with constraint checking (like the current Excel-based approach but more robust).
Do NOT use external solvers like OR-Tools - keep it simple pure Python.`,
      instructions: [
        'Read all existing engine/ files',
        'Implement the Scheduler class in engine/scheduler.py',
        'Core algorithm: for each day, for each time block, assign from pool with rotation',
        'Track assignments per person to detect conflicts and rest violations',
        'Generate exception warnings for: insufficient rest, unfair distribution, unassignable slots',
        'Include an engine/exceptions.py for exception/warning types',
        'Test with the sample data - run the scheduler and print the result',
        'Return summary of the engine capabilities'
      ],
      outputFormat: 'JSON with engine capabilities'
    },
    outputSchema: {
      type: 'object',
      required: ['constraints', 'algorithm'],
      properties: {
        constraints: { type: 'object' },
        algorithm: { type: 'string' }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const engineVerificationTask = defineTask('engine-verification', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 5: Engine Verification',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'QA engineer testing a scheduling engine',
      task: `Test the scheduling engine at ${args.projectDir}.

Run the engine with the sample data and verify:
1. No conflicts (no person in 2 places at same time)
2. All time slots are filled
3. Team pool constraints are respected
4. Rest time violations are detected and reported
5. Assignment distribution is reasonably fair

Run: cd ${args.projectDir} && python -c "from engine.scheduler import Scheduler; from engine.parsers import parse_attendance, parse_requirements; ..."
Fix any bugs found.`,
      instructions: [
        'Read the engine code and sample data',
        'Create a test script tests/test_engine.py',
        'Run the test script',
        'Fix any bugs in the engine',
        'Verify all constraints are satisfied',
        'Print a summary of assignments and exceptions',
        'Return test results'
      ],
      outputFormat: 'JSON with test results'
    },
    outputSchema: {
      type: 'object',
      required: ['passed', 'issues'],
      properties: {
        passed: { type: 'boolean' },
        issues: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const backendTask = defineTask('flask-backend', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 6: Flask API & Backend',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Flask backend developer',
      task: `Build the Flask backend at ${args.projectDir}/app.py.

Read existing code. Implement these routes:
1. GET / - Main dashboard page (renders template)
2. POST /api/generate - Generate schedule from uploaded CSV + YAML config
3. GET /api/schedule - Get current generated schedule as JSON
4. GET /api/person/<name> - Get timeline for a specific person
5. GET /api/exceptions - Get all scheduling exceptions/warnings
6. GET /api/export/excel - Download schedule as Excel file (like the reference format)
7. POST /api/upload/attendance - Upload attendance CSV
8. POST /api/upload/config - Upload requirements YAML

Use the engine to generate schedules. Store results in memory (no database needed).
Support Hebrew content and RTL.`,
      instructions: [
        'Read existing app.py and engine code',
        'Implement all API routes',
        'Use openpyxl for Excel export matching the reference format (merged cells, colors)',
        'Handle file uploads for CSV and YAML',
        'Add proper error handling and JSON responses',
        'Test each endpoint works',
        'Return list of endpoints implemented'
      ],
      outputFormat: 'JSON with endpoints'
    },
    outputSchema: {
      type: 'object',
      required: ['endpoints'],
      properties: {
        endpoints: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const dashboardTask = defineTask('dashboard-ui', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 7: Dashboard UI',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Frontend developer building a simple dashboard',
      task: `Build the dashboard UI at ${args.projectDir}/templates/ and ${args.projectDir}/static/.

Read the existing Flask routes in app.py. Build a SIMPLE, CLEAN dashboard with:

1. Main page (templates/index.html):
   - File upload area for attendance CSV and requirements YAML
   - "Generate Schedule" button
   - Schedule table view (like the Excel output - color-coded blocks, merged cells)
   - List of exceptions/warnings with visual indicators

2. Person timeline view:
   - Clickable person names in the schedule
   - Shows a timeline bar for each person across all days
   - Color-coded by task type
   - Red indicators for exceptions (too little rest, overloaded)

3. Static files:
   - static/style.css - Clean RTL Hebrew styling, color scheme matching the Excel
   - static/app.js - Fetch API calls, dynamic rendering

IMPORTANT: Keep it VERY simple. Vanilla HTML/CSS/JS only. No frameworks, no build tools.
RTL direction for Hebrew. Clean, military-style aesthetic.`,
      instructions: [
        'Read existing Flask routes and templates',
        'Create templates/index.html with Jinja2',
        'Create templates/person.html for person timeline',
        'Create static/style.css with RTL support and color scheme',
        'Create static/app.js with fetch calls to the API',
        'Make the schedule table match the Excel color scheme (blue/pink/green for 8h blocks)',
        'Add exception indicators (red borders, warning icons)',
        'Keep it simple - no npm, no build tools, no frameworks',
        'Return summary of UI components'
      ],
      outputFormat: 'JSON with UI components'
    },
    outputSchema: {
      type: 'object',
      required: ['pages', 'components'],
      properties: {
        pages: { type: 'array', items: { type: 'string' } },
        components: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const integrationTestTask = defineTask('integration-test', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 8: Integration & E2E Test',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'QA engineer performing integration testing',
      task: `Run an end-to-end integration test of the שבצק app at ${args.projectDir}.

1. Start the Flask server
2. Upload the sample attendance CSV and requirements YAML
3. Generate a schedule
4. Verify the schedule JSON has no conflicts
5. Check person timelines
6. Check exceptions are properly detected
7. Download the Excel export and verify it has content
8. Test the dashboard renders properly (check HTML output)

Fix any bugs found during testing.
Reference files are at ${args.referenceDir} for comparison.`,
      instructions: [
        'Set up a Python virtual environment if needed',
        'Install dependencies from requirements.txt',
        'Start the Flask server in background',
        'Use curl or Python requests to test all endpoints',
        'Fix any bugs found',
        'Stop the server',
        'Return test results and any issues fixed'
      ],
      outputFormat: 'JSON with test results'
    },
    outputSchema: {
      type: 'object',
      required: ['passed', 'fixedBugs'],
      properties: {
        passed: { type: 'boolean' },
        fixedBugs: { type: 'array', items: { type: 'string' } },
        testResults: { type: 'object' }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));

export const polishTask = defineTask('polish-docs', (args, taskCtx) => ({
  kind: 'agent',
  title: 'Phase 9: Polish & Documentation',
  agent: {
    name: 'general-purpose',
    prompt: {
      role: 'Senior developer doing final polish',
      task: `Final polish on the שבצק app at ${args.projectDir}.

1. Create a clear README.md with:
   - What it does
   - How to run (run.sh)
   - CSV format documentation with examples
   - YAML config format documentation with examples
   - Screenshots/descriptions of the dashboard
   - How to customize tasks and constraints

2. Add inline comments in Hebrew where relevant for the military context
3. Ensure config examples are well-documented with comments
4. Make sure run.sh works end-to-end
5. Clean up any unused code or files`,
      instructions: [
        'Read all project files',
        'Create comprehensive README.md',
        'Add comments to config files',
        'Verify run.sh works',
        'Clean up code',
        'Return summary'
      ],
      outputFormat: 'JSON with summary'
    },
    outputSchema: {
      type: 'object',
      required: ['filesUpdated'],
      properties: {
        filesUpdated: { type: 'array', items: { type: 'string' } }
      }
    }
  },
  io: {
    inputJsonPath: `tasks/${taskCtx.effectId}/input.json`,
    outputJsonPath: `tasks/${taskCtx.effectId}/result.json`
  }
}));
