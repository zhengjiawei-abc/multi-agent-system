import { flowState } from "./state.js";
import { els } from "./dom.js";
import { addLog, agentById } from "./dashboard.js";
import { renderTrace } from "./trace.js";
import { renderAll } from "./navigation.js";
import { loadCodeArtifacts, loadIssues } from "./activity.js";

let refreshTimer;

export function applySnapshot(snapshot) {
  const incomingAgents = snapshot.agents || [];
  const incomingTasks = snapshot.tasks || [];
  const incomingEvents = snapshot.events || [];
  flowState.backendQueueStats = snapshot.queue || flowState.backendQueueStats;
  flowState.projectDeliveries = Array.isArray(snapshot.deliveries) ? snapshot.deliveries : flowState.projectDeliveries;

  incomingAgents.forEach((incoming) => {
    const agent = agentById(incoming.id);
    if (!agent) return;
    agent.x = incoming.x;
    agent.y = incoming.y;
    agent.status = incoming.status;
    agent.currentTaskId = incoming.current_task_id;
    agent.activity = incoming.activity || "";
    agent.peerFeedback = incoming.peer_feedback || null;
    agent.artifactId = incoming.artifact_id ?? null;
  });


  flowState.tasks = incomingTasks.filter((incoming) => incoming.status !== "done").map((incoming, index) => ({
    id: index + 1,
    backendId: incoming.id,
    title: incoming.title,
    owner: incoming.owner_id,
    station: [incoming.station_x, incoming.station_y],
    status: incoming.status,
    source: incoming.source || "quantumflow",
  }));

  flowState.currentTaskIndex = flowState.tasks.findIndex((task) => task.status === "active" || task.status === "blocked");
  renderTrace(snapshot);
  renderAll();
  // Coalesce bursts of handoff events without dropping the final delivery.
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(() => {
    loadCodeArtifacts();
    loadIssues();
  }, 160);

  els.log.innerHTML = "";
  incomingEvents.forEach((event) => addLog(event.message, agentById(event.agent_id)?.name || event.agent_id, event.created_at));
}
