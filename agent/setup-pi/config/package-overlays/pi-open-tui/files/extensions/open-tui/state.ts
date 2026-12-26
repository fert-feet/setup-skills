import type { Usage } from "@earendil-works/pi-ai";
import type { ExtensionContext } from "@earendil-works/pi-coding-agent";
import type { OpenTuiConfig } from "./config.ts";
import { calculateDeepSeekCny } from "./deepseek-pricing.ts";
import type { GitStatus } from "./git.ts";
import { emptyGitStatus } from "./git.ts";
import type { RuntimeInfo } from "./runtime.ts";
import { finiteOrZero, formatProviderLabel } from "./utils.ts";

export interface FooterState {
	git: GitStatus;
	runtime: RuntimeInfo | null;
	workingSince: number | undefined;
	lastDoneIn: number | undefined;
}

export interface UsageTotals {
	input: number;
	output: number;
	cacheRead: number;
	cacheWrite: number;
	cost: number;
	/** Cost in CNY: official DeepSeek prices when known, otherwise USD × usdToCnyRate. */
	costCny: number;
	latestCacheHitRate: number | undefined;
}

let usageCache: {
	sessionManager: ExtensionContext["sessionManager"];
	leafId: string | null;
	costCurrency: OpenTuiConfig["costCurrency"];
	usdToCnyRate: number;
	totals: UsageTotals;
} | undefined;

export function getUsageTotals(ctx: ExtensionContext, config: OpenTuiConfig): UsageTotals {
	const { sessionManager } = ctx;
	const leafId = sessionManager.getLeafId();
	if (
		usageCache?.sessionManager === sessionManager &&
		usageCache.leafId === leafId &&
		usageCache.costCurrency === config.costCurrency &&
		usageCache.usdToCnyRate === config.usdToCnyRate
	) return usageCache.totals;

	const totals: UsageTotals = {
		input: 0, output: 0, cacheRead: 0, cacheWrite: 0, cost: 0, costCny: 0,
		latestCacheHitRate: undefined,
	};
	let lastProvider: string | undefined;
	let lastModel: string | undefined;
	for (const entry of sessionManager.getEntries()) {
		let u: Usage | undefined;
		let updateCacheHitRate = false;
		let provider: string | undefined;
		let model: string | undefined;
		let timestampMs: number | undefined = Date.parse(entry.timestamp);
		if (entry.type === "message" && entry.message.role === "assistant") {
			u = entry.message.usage;
			updateCacheHitRate = true;
			provider = entry.message.provider;
			model = entry.message.responseModel ?? entry.message.model;
			lastProvider = provider;
			lastModel = model;
			if (typeof entry.message.timestamp === "number") timestampMs = entry.message.timestamp;
		} else if (entry.type === "message" && entry.message.role === "toolResult") {
			u = entry.message.usage;
			provider = lastProvider;
			model = lastModel;
		} else if (entry.type === "usage") {
			u = entry.usage;
			provider = entry.provider;
			model = entry.model;
		} else if (entry.type === "branch_summary" || entry.type === "compaction") {
			u = entry.usage;
			provider = lastProvider;
			model = lastModel;
		}
		if (!u) continue;
		const input = finiteOrZero(u.input);
		const cacheRead = finiteOrZero(u.cacheRead);
		const cacheWrite = finiteOrZero(u.cacheWrite);
		// input matches /session's "uncached" total: cacheWrite is billed near full
		// price (fresh content), only cacheRead is discounted repeat content.
		totals.input += input + cacheWrite;
		totals.output += finiteOrZero(u.output);
		totals.cacheRead += cacheRead;
		totals.cacheWrite += cacheWrite;
		const costUsd = finiteOrZero(u.cost?.total);
		totals.cost += costUsd;
		const deepseekCny = calculateDeepSeekCny(provider, model, u, timestampMs);
		totals.costCny += deepseekCny ?? costUsd * config.usdToCnyRate;
		if (updateCacheHitRate) {
			const promptTokens = input + cacheRead + cacheWrite;
			totals.latestCacheHitRate = promptTokens > 0
				? (cacheRead / promptTokens) * 100
				: undefined;
		}
	}
	usageCache = {
		sessionManager,
		leafId,
		costCurrency: config.costCurrency,
		usdToCnyRate: config.usdToCnyRate,
		totals,
	};
	return totals;
}

let contextUsageCache: {
	sessionManager: ExtensionContext["sessionManager"];
	sessionId: string;
	leafId: string | null;
	model: ExtensionContext["model"];
	contextWindow: number | undefined;
	usage: ContextUsage;
} | undefined;

/** Drops the usage totals and the context usage cache; call it on message completion, compaction, tree changes, session start and shutdown. */
export function invalidateUsageCache(): void {
	usageCache = undefined;
	contextUsageCache = undefined;
}

export type ContextUsage = ReturnType<ExtensionContext["getContextUsage"]>;
const VIRTUAL_MODEL_API = "pi-virtual";

// Pi renders the footer on every frame, and ctx.getContextUsage() rebuilds the session projection
// and branch on every call. The projection only changes when the session leaf moves (every append),
// on compaction and tree navigation, or when the model changes, so cache it the way Pi's own footer
// does and drop it from invalidateUsageCache(). Virtual models are not cached across frames: Pi may
// refresh the routed physical model catalog while idle, which changes the context window without
// touching the session or ctx.model. The footer looks them up once per render instead.
export function getContextUsageCached(ctx: ExtensionContext): ContextUsage {
	const { sessionManager } = ctx;
	const model = ctx.model;
	if (model?.api === VIRTUAL_MODEL_API) return ctx.getContextUsage();
	const sessionId = sessionManager.getSessionId();
	const leafId = sessionManager.getLeafId();
	const contextWindow = model?.contextWindow;
	const cached = contextUsageCache;
	if (cached &&
		cached.sessionManager === sessionManager &&
		cached.sessionId === sessionId &&
		cached.leafId === leafId &&
		cached.model === model &&
		cached.contextWindow === contextWindow) {
		return cached.usage;
	}
	const usage = ctx.getContextUsage();
	contextUsageCache = { sessionManager, sessionId, leafId, model, contextWindow, usage };
	return usage;
}

export function createInitialState(): FooterState {
	return {
		git: emptyGitStatus(),
		runtime: null,
		workingSince: undefined,
		lastDoneIn: undefined,
	};
}

export interface ModelMeta {
	provider: string;
	model: string;
	effort: string | undefined;
}

export function getModelMeta(
	ctx: ExtensionContext,
	getThinkingLevel: () => string,
	capitalizeProviderName: boolean,
): ModelMeta {
	const provider = formatProviderLabel(ctx.model?.provider, capitalizeProviderName);
	const model = ctx.model?.name ?? ctx.model?.id ?? "no-model";
	const reasoning = ctx.model?.reasoning ?? false;
	const effort = reasoning ? getThinkingLevel() : undefined;
	return { provider, model, effort };
}
