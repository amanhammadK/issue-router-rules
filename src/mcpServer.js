import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { ticketSchema } from "./schemas.js";
import { classifyTicket } from "./classifier.js";

/**
 * Sets up and returns the MCP Server instance
 * @returns {McpServer}
 */
export function setupServer() {
    const server = new McpServer({
        name: "ticket-classifier-ai",
        version: "1.0.0",
    });

    server.tool(
        "classify_ticket",
        "Classify an IT support ticket by category, urgency, and routing",
        ticketSchema.shape,
        async (args) => {
            try {
                const parsed = ticketSchema.parse(args);
                const result = classifyTicket({
                    subject: parsed.subject,
                    description: parsed.description,
                });

                if (parsed.priorityHint) {
                    result.urgency = parsed.priorityHint;
                }

                result.routing_group =
                    result.urgency === "critical"
                        ? "L3_Support"
                        : result.urgency === "high"
                          ? "L2_Engineering"
                          : "L1_Helpdesk";

                result.auto_reply = `We have received your ${result.category.replace(/_/g, " ")} ticket regarding "${parsed.subject}". Priority: ${result.urgency}. Our ${result.suggested_team} team will respond shortly.`;

                return {
                    content: [
                        {
                            type: "text",
                            text: JSON.stringify(result, null, 2),
                        },
                    ],
                };
            } catch (error) {
                if (error.name === "ZodError") {
                    throw new Error(`Validation Error: ${error.message}`, {
                        cause: error,
                    });
                }
                throw error;
            }
        },
    );

    return server;
}
