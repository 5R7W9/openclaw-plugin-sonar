export interface SidecarClientOptions {
    gatewayUrl: string;
    token?: string;
    timeoutMs: number;
    fetchImpl?: typeof fetch;
}
export interface SidecarClient {
    health(): Promise<unknown>;
    listen(params: Record<string, unknown>): Promise<unknown>;
    startDiary(params: Record<string, unknown>): Promise<unknown>;
    stopDiary(): Promise<unknown>;
    events(params: Record<string, unknown>): Promise<unknown>;
    day(params: Record<string, unknown>): Promise<unknown>;
}
export declare function createSidecarClient(options: SidecarClientOptions): SidecarClient;
