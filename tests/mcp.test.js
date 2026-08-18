import { setupServer } from "../src/mcpServer.js";

describe("MCP Server", () => {
    let server;

    beforeEach(() => {
        server = setupServer();
    });

    test("should initialize successfully", () => {
        expect(server).toBeDefined();
    });
});
