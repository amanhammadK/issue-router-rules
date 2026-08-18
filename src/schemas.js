import { z } from "zod";

export const ticketSchema = z.object({
    subject: z.string().describe("Ticket subject"),
    description: z.string().describe("Ticket description body"),
    priorityHint: z.enum(["low", "medium", "high", "critical"]).optional()
});
