# Connecting the React frontend to the Doxa agent

The integration branch starts from frontend commit 1fa0d33. Keep the existing demo services for UI work. Changes to live assistant rendering belong in src/components/agent and requests go through src/services/agentApi.js. The current entry points are AiPanel and ResponsableAssistantPage. ChatContext and ChatMessageList are separate, unused components in this revision.

## Local development

1. Start the team's backend on 127.0.0.1:8000. Use a test account. Even when the agent uses mock scheduling, real login and role lookup require this service.
2. From the agentic folder with its Python environment active, run `python -m uvicorn app.main:app --port 8001`. Set the provider credentials in the agent environment only. Use BACKEND_MODE=mock for simulated workflow data or http for the operations supported by the current adapter.
3. From frontend run `npm ci`. Create .env.local with `VITE_DEMO=false` and run `npm run dev`. Restart Vite after changing settings. With no override, demo login and scripted chat remain available. Use a dedicated browser tab for each account.
4. Vite proxies /doxa-agent to port 8001 and /doxa-backend to port 8000. For deployment configure equivalent same-origin proxies or set VITE_AGENT_URL and VITE_BACKEND_URL to approved origins with CORS. Preserve Authorization and disable response buffering on SSE routes. Do not put secrets in VITE variables.

## Integration boundaries

- Authentication uses login, forced password change, me, refresh and logout. Tokens are kept in memory. Reloading the page requires another login. Use server conversation history to resume.
- Manager uses the dedicated /assistant screen. The final button sends confirm=true to the manager conversation submit endpoint. HR gets read-only request summaries. Other internal roles use the floating chat. Initial turns use JSON and follow-ups use authenticated POST streams.
- Confirm and cancel use action IDs on the configured agent origin only. Never run the local demo confirmation handler in live mode. On executed actions the frontend dispatches doxa:action-executed so dashboard owners can refresh their authorized data. Dashboard forms and lists still use the frontend demo store.
- Plan generation and assessor kits currently depend on mock scheduling support. Run details are read from /orchestrations/{id}. Recruiter evidence search appears only when health advertises evidence_enabled. The agent must enforce scope for every request.
- The backend invitation route /entretien/confirmer/:token is public. Configure the backend PUBLIC_APP_URL to the actual frontend origin. The page performs no write on GET. Only the confirmation button calls the backend. Requesting an alternative through production links still awaits a backend contract. Agent demo links belong to the agent service and must not be reused as backend tokens.
- Test ownership remains with Riadh. Verify the role mapping, expired sessions, stale proposals, repeated clicks, cross-user isolation, streaming interruption and history recovery against a shared environment before release.
