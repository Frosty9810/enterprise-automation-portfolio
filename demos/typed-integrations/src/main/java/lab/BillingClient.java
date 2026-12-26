package lab;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

public final class BillingClient {
    private static final int MAX_PAGES = 10;
    private static final Duration TIMEOUT = Duration.ofSeconds(3);
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .enable(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY);

    public record FailedInvoice(String eventId, String invoiceId, String caseId,
                                int attemptCount, long amountRemaining, String currency) {}

    public static void main(String[] args) {
        if (args.length != 1 || !args[0].matches("[0-9]{1,5}")) {
            System.err.println("Usage: java -jar billing-client.jar PORT");
            System.exit(2);
        }
        int port = Integer.parseInt(args[0]);
        if (port < 1 || port > 65535) {
            System.err.println("PORT must be between 1 and 65535");
            System.exit(2);
        }
        try (var client = HttpClient.newBuilder()
                .connectTimeout(TIMEOUT)
                .followRedirects(HttpClient.Redirect.NEVER)
                .proxy(HttpClient.Builder.NO_PROXY)
                .build()) {
            List<FailedInvoice> events = fetch(client, port);
            System.out.println(JSON.writeValueAsString(events));
        } catch (IOException | IllegalArgumentException e) {
            System.err.println("Billing feed failed: " + (e instanceof IllegalArgumentException
                    ? e.getMessage() : "HTTP or JSON error"));
            System.exit(1);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            System.err.println("Billing feed interrupted");
            System.exit(1);
        }
    }

    private static List<FailedInvoice> fetch(HttpClient client, int port)
            throws IOException, InterruptedException {
        String base = "http://127.0.0.1:" + port + "/billing/events";
        List<FailedInvoice> events = new ArrayList<>();
        Set<String> cursors = new HashSet<>();
        String cursor = null;
        for (int page = 0; page < MAX_PAGES; page++) {
            URI uri = URI.create(cursor == null ? base : base + "?cursor=" + cursor);
            var request = HttpRequest.newBuilder(uri).timeout(TIMEOUT)
                    .header("Accept", "application/json").GET().build();
            var response = client.send(request, HttpResponse.BodyHandlers.ofByteArray());
            require(response.statusCode() == 200, "HTTP " + response.statusCode());

            JsonNode envelope = JSON.readTree(response.body());
            require(envelope != null && envelope.isObject(), "expected a page object");
            JsonNode items = envelope.path("events");
            require(items.isArray(), "events must be an array");
            for (JsonNode item : items) {
                events.add(decode(item));
            }
            JsonNode next = envelope.path("nextCursor");
            if (next.isNull()) {
                return events;
            }
            require(next.isTextual() && next.textValue().matches("[A-Za-z0-9_-]{1,64}"),
                    "invalid nextCursor");
            cursor = next.textValue();
            require(cursors.add(cursor), "repeated nextCursor");
        }
        throw new IllegalArgumentException("page limit exceeded");
    }

    // Read model only; the billing service owns the recovery workflow.
    private static FailedInvoice decode(JsonNode event) {
        var invoice = event.path("data").path("object");
        require(event.path("livemode").isBoolean() && !event.path("livemode").booleanValue(),
                "expected a synthetic event");
        require("invoice.payment_failed".equals(event.path("type").textValue())
                && "invoice".equals(invoice.path("object").textValue())
                && "open".equals(invoice.path("status").textValue()), "expected an open failed invoice");
        var attempts = invoice.path("attempt_count");
        var amount = invoice.path("amount_remaining");
        require(attempts.isIntegralNumber() && attempts.canConvertToInt()
                && attempts.intValue() > 0, "invalid attempt_count");
        require(amount.isIntegralNumber() && amount.canConvertToLong()
                && amount.longValue() > 0, "invalid amount_remaining");
        return new FailedInvoice(text(event, "id", "evt_[A-Za-z0-9_]+"),
                text(invoice, "id", "in_[A-Za-z0-9_]+"),
                text(invoice.path("metadata"), "case_id", "500[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?"),
                attempts.intValue(), amount.longValue(), text(invoice, "currency", "[a-z]{3}"));
    }

    private static String text(JsonNode node, String field, String pattern) {
        String value = node.path(field).textValue();
        require(value != null && value.matches(pattern), "invalid " + field);
        return value;
    }

    private static void require(boolean valid, String message) {
        if (!valid) {
            throw new IllegalArgumentException(message);
        }
    }
}
