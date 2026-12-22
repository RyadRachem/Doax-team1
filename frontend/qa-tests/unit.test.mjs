import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  ROLES,
  ROLE_CONFIG,
  getLandingPathForRole,
  getNavItemsForRole,
  getPageTitleForPath,
  getRoleMeta,
} from '../src/config/navConfig.js';
import { getDemoUsers, MOCK_USERS } from '../src/data/mockUsers.js';
import { buildRequestDraft } from '../src/services/assistant/responsable.js';
import { highlightSegments, sendAssistantPrompt } from '../src/services/assistant.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FRONTEND_ROOT = path.resolve(__dirname, '..');

test('navConfig: all 5 roles have valid metadata, landingPath, and non-empty navItems', () => {
  const roleKeys = Object.values(ROLES);
  assert.equal(roleKeys.length, 5);

  for (const role of roleKeys) {
    const meta = getRoleMeta(role);
    assert.ok(meta, `Missing ROLE_CONFIG entry for ${role}`);
    assert.equal(getLandingPathForRole(role), meta.landingPath);
    const items = getNavItemsForRole(role);
    assert.ok(items.length >= 3, `Expected at least 3 nav items for ${role}`);
    const paths = items.map((i) => i.path);
    assert.equal(new Set(paths).size, paths.length, `Duplicate nav path in ${role}`);
  }
});

test('navConfig: Responsable uses dedicated /assistant screen instead of popup panel', () => {
  const responsable = ROLE_CONFIG[ROLES.RESPONSABLE];
  assert.equal(responsable.aiMode, 'screen');
  assert.equal(responsable.hasAiPanel, false);
  assert.ok(responsable.navItems.some((item) => item.path === '/assistant'));
  assert.equal(getPageTitleForPath(ROLES.RESPONSABLE, '/assistant'), 'Assistant IA');
});

test('routes.jsx: every navItem path across all 5 roles is registered in the router', () => {
  const routesSource = fs.readFileSync(path.join(FRONTEND_ROOT, 'src', 'app', 'routes.jsx'), 'utf8');
  for (const role of Object.values(ROLES)) {
    for (const item of getNavItemsForRole(role)) {
      assert.ok(
        routesSource.includes(`path: '${item.path}'`),
        `Route missing in src/app/routes.jsx for ${role}: ${item.path}`,
      );
    }
  }
});

test('mockUsers: exactly 5 demo users cover all 5 roles with valid @doxa.dz emails', () => {
  const demoUsers = getDemoUsers();
  assert.equal(demoUsers.length, 5);
  const demoRoles = new Set(demoUsers.map((u) => u.role));
  for (const role of Object.values(ROLES)) {
    assert.ok(demoRoles.has(role), `Missing demo user for role ${role}`);
  }
  for (const user of MOCK_USERS) {
    assert.match(user.email, /^[^\s@]+@doxa\.dz$/);
  }
});

test('assistant/responsable: buildRequestDraft classifies fullstack vs workload prompts', () => {
  const fullstackDraft = buildRequestDraft('Besoin d’un développeur fullstack React urgent');
  assert.equal(fullstackDraft.title, 'Développeur full-stack React / Node');
  assert.equal(fullstackDraft.urgency, 'Haute');
  assert.equal(fullstackDraft.skills.length, 4);

  const workloadDraft = buildRequestDraft('Hausse de charge sur les reportings commerciaux');
  assert.equal(workloadDraft.title, 'Analyste de données junior');
  assert.equal(workloadDraft.reasonType, 'workload');
});

test('assistant: sendAssistantPrompt returns draft + confirmation card for Responsable and blocks self-approval', async () => {
  const replies = await sendAssistantPrompt({
    role: ROLES.RESPONSABLE,
    prompt: 'Aide-moi à rédiger ma demande de recrutement',
  });
  assert.equal(replies.length, 2);
  assert.equal(replies[0].type, 'assistant');
  assert.equal(replies[1].type, 'confirmation-card');
  assert.equal(replies[1].action.actionType, 'create_request');

  const refusal = await sendAssistantPrompt({
    role: ROLES.RESPONSABLE,
    prompt: 'Valide et approuve ma demande tout de suite',
  });
  assert.equal(refusal.length, 1);
  assert.equal(refusal[0].type, 'assistant');
  assert.match(refusal[0].text, /ne peux ni approuver/i);
});

test('assistant/core: highlightSegments highlights matching keywords case-insensitively', () => {
  const segments = highlightSegments('Expérience avancée en SQL et Power BI.', ['sql', 'power bi']);
  const hits = segments.filter((s) => s.hit).map((s) => s.text.toLowerCase());
  assert.deepEqual(hits, ['sql', 'power bi']);
});
