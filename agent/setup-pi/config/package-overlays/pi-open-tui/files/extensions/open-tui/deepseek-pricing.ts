import type { Usage } from "@earendil-works/pi-ai";

/**
 * Official DeepSeek CNY prices (元 / 百万 tokens), from
 * https://api-docs.deepseek.com/zh-cn/quick_start/pricing/
 * [off-peak, peak]. Peak is Beijing time Mon–Fri 09:00–12:00 and 14:00–18:00,
 * excluding Chinese statutory holidays (holidays are not modeled here, so a
 * weekday holiday is treated as peak).
 */
interface DeepSeekPrice {
	cacheRead: [number, number];
	input: [number, number];
	output: [number, number];
}

const FLASH_PRICE: DeepSeekPrice = {
	cacheRead: [0.02, 0.04],
	input: [1, 2],
	output: [4, 8],
};

const PRO_PRICE: DeepSeekPrice = {
	cacheRead: [0.15, 0.3],
	input: [4.5, 9],
	output: [13.5, 27],
};

const DEEPSEEK_PRICES: Record<string, DeepSeekPrice> = {
	"deepseek-flash": FLASH_PRICE,
	"deepseek-v4-flash": FLASH_PRICE,
	"deepseek-v4-flash-vision-exp": FLASH_PRICE,
	"deepseek-chat": FLASH_PRICE,
	"deepseek-reasoner": FLASH_PRICE,
	"deepseek-v4-pro": PRO_PRICE,
};

const BEIJING_OFFSET_MS = 8 * 60 * 60 * 1000;

/** True when the provider/model uses the official DeepSeek CNY price table. */
export function isDeepSeekPricedModel(provider: string | undefined, modelId: string | undefined): boolean {
	return Boolean(modelId && DEEPSEEK_PRICES[modelId] && (provider === "deepseek" || modelId.startsWith("deepseek")));
}

/** True during DeepSeek peak hours (Beijing time, weekdays 09–12 and 14–18). */
export function isDeepSeekPeak(timestampMs: number): boolean {
	if (!Number.isFinite(timestampMs)) return true;
	// China has no DST, so a fixed +8h shift is exact.
	const bj = new Date(timestampMs + BEIJING_OFFSET_MS);
	const day = bj.getUTCDay(); // 0 Sun … 6 Sat
	if (day === 0 || day === 6) return false;
	const minutes = bj.getUTCHours() * 60 + bj.getUTCMinutes();
	return (minutes >= 9 * 60 && minutes < 12 * 60) || (minutes >= 14 * 60 && minutes < 18 * 60);
}

function finiteOrZero(value: unknown): number {
	return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/**
 * Official CNY cost for one DeepSeek request, or undefined when the entry is
 * not a recognized DeepSeek model. Cache writes are treated as uncached input.
 */
export function calculateDeepSeekCny(
	provider: string | undefined,
	modelId: string | undefined,
	usage: Pick<Usage, "input" | "output" | "cacheRead" | "cacheWrite"> | undefined,
	timestampMs: number | undefined,
): number | undefined {
	if (!usage || !modelId || !isDeepSeekPricedModel(provider, modelId)) return undefined;
	const price = DEEPSEEK_PRICES[modelId]!;
	const idx = isDeepSeekPeak(timestampMs ?? Date.now()) ? 1 : 0;
	const uncachedInput = finiteOrZero(usage.input) + finiteOrZero(usage.cacheWrite);
	const cacheRead = finiteOrZero(usage.cacheRead);
	const output = finiteOrZero(usage.output);
	return (
		uncachedInput * price.input[idx] +
		cacheRead * price.cacheRead[idx] +
		output * price.output[idx]
	) / 1_000_000;
}
