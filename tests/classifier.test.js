import { classifyTicket } from "../src/classifier.js";

describe("Classifier Logic", () => {
    it("should classify technical support correctly", () => {
        const result = classifyTicket({
            subject: "Server crash",
            description: "The main database server is down and urgent."
        });
        
        expect(result.category).toBe("Technical Support");
        expect(result.priority).toBe("Critical");
    });

    it("should classify billing correctly", () => {
        const result = classifyTicket({
            subject: "Refund request",
            description: "I was double charged on my invoice."
        });
        
        expect(result.category).toBe("Billing");
        expect(result.priority).toBe("High");
    });
});
