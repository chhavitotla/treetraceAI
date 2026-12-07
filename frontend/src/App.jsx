import { Component, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "Not provided";
  return Number(value).toLocaleString(undefined, { maximumSignificantDigits: 6 });
}

function formatFrequency(value) { return `${formatNumber(value)} occurrences/year`; }

class AppErrorBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  render() {
    if (this.state.failed) return <main className="app-fallback"><h1>This analysis could not be displayed.</h1><p>Reload the app to clear the failed view, then start a new analysis.</p><button onClick={() => window.location.reload()}>Reload app</button></main>;
    return this.props.children;
  }
}

function conditionClauses(value) {
  if (!Array.isArray(value) || value.length === 0) return [];
  if (value.every((item) => item && typeof item === "object" && !Array.isArray(item))) return [value];
  return value.filter(Array.isArray);
}

export default function App() {
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState([]);
  const [analysisStep, setAnalysisStep] = useState(1);
  const [loading, setLoading] = useState(false);

  const newAnalysis = () => {
    setDraft(""); setMessages([]); setAnalysisStep(1);
  };

  const runAnalysis = async (scenario) => {
    const response = await fetch(`${API_URL}/api/analyze`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scenario }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || "The event-tree calculation could not be completed.");
    setAnalysisStep(payload.steps.length);
    setMessages((current) => [...current, { role: "assistant", type: "analysis", analysis: payload }]);
  };

  const sendMessage = async () => {
    const prompt = draft.trim();
    if (!prompt || loading) return;
    setLoading(true);
    setDraft("");
    setMessages((current) => [...current, { role: "user", text: prompt }, { role: "assistant", type: "extracting" }]);
    try {
      const response = await fetch(`${API_URL}/api/extract`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: prompt, model: "llama3.2" }),
      });
      const extraction = await response.json();
      if (!response.ok) throw new Error(extraction.detail || "Ollama could not interpret the scenario.");
      setMessages((current) => current.map((message, index) => index === current.length - 1 && message.type === "extracting" ? { role: "assistant", type: "extraction", extraction } : message));
    } catch (requestError) {
      setMessages((current) => current.map((message, index) => index === current.length - 1 && message.type === "extracting" ? { role: "assistant", type: "request-error", text: requestError.message } : message));
    }
    finally { setLoading(false); }
  };

  const continueWithExtraction = async (extraction) => {
    if (!extraction) return;
    const frequency = extraction.initiating_event?.frequency_per_year;
    const functions = extraction.safety_functions || [];
    const rules = extraction.classification?.unsafe_branch_rules || [];
    if (frequency === null || frequency === undefined || functions.length === 0 || functions.some((item) => item.failure_probability_on_demand === null || item.failure_probability_on_demand === undefined) || rules.length === 0 || (extraction.uncertainties || []).length > 0) {
      setMessages((current) => [...current, { role: "assistant", type: "request-error", text: "Resolve the listed uncertainties and fill every required frequency, PFD, and unsafe branch rule before calculation." }]);
      return;
    }
    const scenario = {
      initiating_event: extraction.initiating_event,
      safety_functions: functions.map((item, index) => ({ ...item, id: item.id || `function_${index + 1}`, order: item.order || index + 1, name: item.name, failure_probability_on_demand: Number(item.failure_probability_on_demand), applicability_notes: item.applicability_notes || "", applies_when: item.applies_when || [] })),
      outcomes: extraction.outcomes || [{ name: "Safe outcome", unsafe: false }, { name: "Unsafe consequence", unsafe: true }],
      classification: { unsafe_branch_rules: rules }, assumptions: extraction.assumptions || [],
    };
    setLoading(true);
    setMessages((current) => [...current, { role: "assistant", type: "calculating" }]);
    try {
      await runAnalysis(scenario);
      setMessages((current) => current.filter((message) => message.type !== "calculating"));
    }
    catch (requestError) {
      setMessages((current) => [...current.filter((message) => message.type !== "calculating"), { role: "assistant", type: "request-error", text: requestError.message }]);
    }
    finally { setLoading(false); }
  };

  return <AppErrorBoundary><div className="app-shell">
    <aside className="sidebar">
      <div className="sidebar-brand"><span className="sidebar-mark">TT</span><strong>Tree Trace AI</strong></div>
      <button className="sidebar-new-chat" onClick={newAnalysis}><span>＋</span> New chat</button>
      <div className="sidebar-label">About</div>
      <div className="sidebar-info">
        <p>Event tree analysis for chemical process safety.</p>
        <span>Follow an initiating event through protection layers to its outcomes.</span>
        <div className="sidebar-flow"><i>Event</i><b>→</b><i>Safeguards</i><b>→</b><i>Outcome</i></div>
      </div>
    </aside>
    <main className="chat-shell">
      <section id="conversation" className={`conversation ${messages.length === 0 ? "empty-conversation" : ""}`}>
        {messages.length === 0 ? <Welcome value={draft} onChange={setDraft} onSend={sendMessage} loading={loading} /> : messages.map((message, index) => <Message key={`${message.role}-${index}`} message={message} analysisStep={analysisStep} setAnalysisStep={setAnalysisStep} onContinue={continueWithExtraction} loading={loading} />)}
      </section>
      {messages.length > 0 && <Composer value={draft} onChange={setDraft} onSend={sendMessage} loading={loading} />}
    </main>
  </div></AppErrorBoundary>;
}

function Welcome({ value, onChange, onSend, loading }) {
  return <div className="welcome-panel"><h1>What would you like to analyze?</h1><Composer value={value} onChange={onChange} onSend={onSend} loading={loading} inline /></div>;
}

function Message({ message, analysisStep, setAnalysisStep, onContinue, loading }) {
  if (message.role === "user") return <div className="message-row user-row"><div className="user-message">{message.text}</div></div>;
  if (message.type === "extracting" || message.type === "calculating") return <div className="message-row assistant-row"><p className="progress-message">{message.type === "extracting" ? "Analyzing…" : "Calculating…"}</p><div className="progress-indicator"><span /></div></div>;
  if (message.type === "request-error") return <div className="message-row assistant-row"><p className="request-error-message">{message.text}</p></div>;
  if (message.type === "extraction") return <div className="message-row assistant-row"><ExtractionCard extraction={message.extraction} onContinue={onContinue} loading={loading} /></div>;
  return <div className="message-row assistant-row"><AnalysisCard analysis={message.analysis} step={analysisStep} setStep={setAnalysisStep} /></div>;
}

function EventTreeDiagram({ analysis }) {
  const branches = analysis.branches || [];
  const functions = analysis.steps || [];
  const rowGap = 66;
  const top = 72;
  const width = 180 * (functions.length + 1) + 210;
  const height = Math.max(150, top + Math.max(branches.length, 1) * rowGap);
  const nodes = new Map([["root", { key: "root", depth: 0, leaves: [] }]]);
  const edges = new Map();
  branches.forEach((branch, branchIndex) => {
    let parentKey = "root";
    nodes.get("root").leaves.push(branchIndex);
    const prefix = [];
    (branch.events || []).forEach((event, depth) => {
      prefix.push([event.function_id, event.state]);
      const childKey = `node:${JSON.stringify(prefix)}`;
      if (!nodes.has(childKey)) nodes.set(childKey, { key: childKey, depth: depth + 1, leaves: [] });
      nodes.get(childKey).leaves.push(branchIndex);
      const edgeKey = `${parentKey}->${childKey}`;
      if (!edges.has(edgeKey)) edges.set(edgeKey, { from: parentKey, to: childKey, state: event.state });
      parentKey = childKey;
    });
    const terminalKey = `terminal:${branchIndex}`;
    nodes.set(terminalKey, { key: terminalKey, depth: functions.length + 1, leaves: [branchIndex], branch });
    edges.set(`${parentKey}->${terminalKey}`, { from: parentKey, to: terminalKey, state: "terminal" });
  });
  const xForDepth = (depth) => 62 + depth * 180;
  const yFor = (node) => top + ((Math.min(...node.leaves) + Math.max(...node.leaves)) / 2) * rowGap;
  const root = nodes.get("root");
  const terminalX = xForDepth(functions.length + 1);
  const singleDemand = analysis.frequency_basis === "single_demand";
  return <div className="tree-diagram-scroll"><svg role="img" aria-label="Calculated event tree with success, failure, and skipped function paths" width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
    <text x="62" y="22" textAnchor="middle" className="diagram-heading">Initiating event</text>
    {functions.map((item, index) => <text key={item.function_id} x={xForDepth(index + 1)} y="22" textAnchor="middle" className="diagram-heading">{item.function}</text>)}
    <text x={terminalX + 84} y="22" textAnchor="middle" className="diagram-heading">Outcome</text>
    {[...edges.values()].map((edge) => {
      const from = nodes.get(edge.from), to = nodes.get(edge.to);
      const x1 = xForDepth(from.depth) + 8, x2 = xForDepth(to.depth) - (edge.state === "terminal" ? 48 : 8);
      const y1 = yFor(from), y2 = yFor(to), midX = (x1 + x2) / 2;
      const label = edge.state === "success" ? "Success" : edge.state === "failure" ? "Failure" : edge.state === "not_applicable" ? "Bypass" : "";
      return <g key={`${edge.from}-${edge.to}`}><path d={`M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`} className={`diagram-edge ${edge.state}`} />{label && <text x={midX} y={(y1 + y2) / 2 - 4} textAnchor="middle" className={`diagram-edge-label ${edge.state}`}>{label}</text>}</g>;
    })}
    <circle cx={xForDepth(0)} cy={yFor(root)} r="7" className="diagram-root" />
    {[...nodes.values()].filter((node) => node.key.startsWith("node:")).map((node) => <circle key={node.key} cx={xForDepth(node.depth)} cy={yFor(node)} r="5" className="diagram-node" />)}
    <text x={xForDepth(0)} y={yFor(root) + 25} textAnchor="middle" className="diagram-root-label">{analysis.initiating_event?.name || "Initiating event"}</text>
    {branches.map((branch, index) => <g key={`terminal-${index}`}><rect x={terminalX - 48} y={yFor(nodes.get(`terminal:${index}`)) - 19} width="160" height="38" rx="7" className={branch.unsafe ? "diagram-terminal unsafe" : "diagram-terminal safe"} /><text x={terminalX + 32} y={yFor(nodes.get(`terminal:${index}`)) - 2} textAnchor="middle" className="diagram-outcome">{branch.outcome}</text><text x={terminalX + 32} y={yFor(nodes.get(`terminal:${index}`)) + 12} textAnchor="middle" className="diagram-frequency">{singleDemand ? formatNumber(branch.probability) : formatFrequency(branch.frequency_per_year)}</text></g>)}
  </svg></div>;
}

function ExtractionCard({ extraction, onContinue, loading }) {
  const [review, setReview] = useState(() => structuredClone(extraction));
  const init = extraction.initiating_event || {};
  const updateFunction = (index, key, value) => setReview((current) => ({ ...current, safety_functions: current.safety_functions.map((fn, i) => i === index ? { ...fn, [key]: value } : fn) }));
  const clearUncertainty = (index) => setReview((current) => ({ ...current, uncertainties: current.uncertainties.filter((_, i) => i !== index) }));
  const updateRule = (index, value) => setReview((current) => ({ ...current, classification: { ...current.classification, unsafe_branch_rules: current.classification.unsafe_branch_rules.map((rule, i) => i === index ? { ...rule, all_failed_functions: value.split(",").map((id) => id.trim()).filter(Boolean) } : rule) } }));
  const canContinue = Number.isFinite(Number(review.initiating_event?.frequency_per_year)) && Number(review.initiating_event?.frequency_per_year) >= 0 && review.safety_functions?.length > 0 && review.safety_functions.every((fn) => fn.failure_probability_on_demand !== null && fn.failure_probability_on_demand !== undefined && fn.failure_probability_on_demand !== "" && Number.isFinite(Number(fn.failure_probability_on_demand)) && Number(fn.failure_probability_on_demand) >= 0 && Number(fn.failure_probability_on_demand) <= 1 && fn.name?.trim()) && review.classification?.unsafe_branch_rules?.length > 0 && review.outcomes?.length > 0 && review.uncertainties?.length === 0;
  return <div className="extraction-card"><div className="card-heading"><strong>Review inputs</strong></div><div className="fact-grid"><label><small>Initiating event</small><input value={review.initiating_event?.name || ""} onChange={(e) => setReview((v) => ({ ...v, initiating_event: { ...v.initiating_event, name: e.target.value } }))} /></label><label><small>{review.initiating_event?.frequency_basis === "single_demand" ? "Demands for this calculation" : "Frequency / year"}</small><input type="number" min="0" step="any" value={review.initiating_event?.frequency_per_year ?? ""} onChange={(e) => setReview((v) => ({ ...v, initiating_event: { ...v.initiating_event, frequency_per_year: e.target.value === "" ? null : Number(e.target.value) } }))} /></label></div><div className="function-list"><small>Safety functions</small>{(review.safety_functions || []).map((item, index) => <div className="function-review-wrap" key={`${item.id}-${index}`}><div className="function-row review-function"><span>{index + 1}</span><input aria-label={`Safety function ${index + 1}`} value={item.name || ""} onChange={(e) => updateFunction(index, "name", e.target.value)} /><label><small>PFD</small><input aria-label={`PFD for ${item.name || `function ${index + 1}`}`} type="number" min="0" max="1" step="any" value={item.failure_probability_on_demand ?? ""} onChange={(e) => updateFunction(index, "failure_probability_on_demand", e.target.value === "" ? null : Number(e.target.value))} /></label></div>{item.pfd_evidence && <small className="pfd-evidence">{item.pfd_evidence}</small>}</div>)}</div>{review.safety_functions?.some((fn) => conditionClauses(fn.applies_when).length > 0) && <div className="applicability-note">{review.safety_functions.filter((fn) => conditionClauses(fn.applies_when).length > 0).map((fn) => <div key={fn.id}>{fn.name}: {conditionClauses(fn.applies_when).map((clause) => clause.map((condition) => `${condition.function_id} ${condition.state}`).join(" and ")).join(" or ")}</div>)}</div>}{review.classification?.unsafe_branch_rules?.length > 0 && <div className="function-list rule-list"><small>Unsafe branch rules</small>{review.classification.unsafe_branch_rules.map((rule, index) => <label className="rule-row" key={`${rule.outcome}-${index}`}><span>{rule.outcome}</span><input value={(rule.all_failed_functions || []).join(", ")} onChange={(e) => updateRule(index, e.target.value)} /></label>)}</div>}{review.uncertainties?.length > 0 && <div className="uncertainty">{review.uncertainties.map((uncertainty, index) => <div className="uncertainty-row" key={`${uncertainty}-${index}`}><span>{uncertainty}</span><button onClick={() => clearUncertainty(index)}>Resolve</button></div>)}</div>}{review.assumptions?.length > 0 && <details className="review-assumptions"><summary>Assumptions</summary><ul>{review.assumptions.map((item, i) => <li key={i}>{item}</li>)}</ul></details>}<button className="primary-card-button" onClick={() => onContinue(review)} disabled={loading || !canContinue}>Calculate <span>→</span></button></div>;
}

function AnalysisCard({ analysis, step, setStep }) {
  const current = analysis.steps[step - 1] || analysis.steps[analysis.steps.length - 1];
  const singleDemand = analysis.frequency_basis === "single_demand";
  return <div className="analysis-card">
    <div className="result-strip"><div><small>{singleDemand ? "Unsafe probability per demand" : "Unsafe frequency"}</small><strong>{singleDemand ? formatNumber(analysis.unsafe_probability_per_demand) : formatFrequency(analysis.unsafe_frequency_per_year)}</strong></div><div><small>Branches evaluated</small><strong>{analysis.branch_count}</strong></div><div><small>Probability check</small><strong>{formatNumber(analysis.probability_check)}</strong></div></div>
    <div className="tree-header"><h3>Event tree</h3><span className="step-count">{step} / {analysis.steps.length}</span></div>
    <EventTreeDiagram analysis={analysis} />
    <div className="step-tabs">{analysis.steps.map((item) => <button className={step === item.step ? "active" : ""} onClick={() => setStep(item.step)} key={item.step}><span>{item.step}</span>{item.function}</button>)}</div>
    <div className="tree-stage"><div className="branch-grid">{current.branches.map((branch, index) => <div className="branch-card" key={`${branch.events.map((e) => e.state).join("-")}-${index}`}><div className="branch-path">{branch.events.map((event, i) => <span key={`${event.function_id}-${i}`} className={event.state === "failure" ? "failure" : event.state === "not_applicable" ? "skipped" : "success"}>{event.function}: {event.state === "failure" ? "Fail" : event.state === "not_applicable" ? "Skipped" : "Success"}</span>)}</div><div className="branch-values"><div><small>Probability</small><strong>{formatNumber(branch.probability)}</strong></div><div><small>{singleDemand ? "Per-demand probability" : "Frequency/year"}</small><strong>{singleDemand ? formatNumber(branch.probability) : formatNumber(branch.frequency_per_year)}</strong></div></div></div>)}</div></div>
    <div className="unsafe-section"><strong>{singleDemand ? "Single-demand companion check" : "Outcomes"}</strong>{analysis.branches.map((branch, index) => <div className={branch.unsafe ? "unsafe-row" : "safe-row"} key={index}><span>{branch.outcome} · {branch.events.filter((event) => event.state === "failure").map((event) => event.function).join(" + ") || "no failed functions"}</span><strong>{singleDemand ? formatNumber(branch.probability) : formatFrequency(branch.frequency_per_year)}</strong></div>)}</div>
  </div>;
}

function Composer({ value, onChange, onSend, loading, inline = false }) {
  return <div className={`composer-wrap${inline ? " inline-composer" : ""}`}><div className="composer"><textarea value={value} onChange={(event) => onChange(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); onSend(); } }} placeholder="Message Tree Trace AI" rows={1} /><button className="send-button" onClick={onSend} disabled={loading || !value.trim()} aria-label="Send message">{loading ? "…" : "↑"}</button></div></div>;
}
