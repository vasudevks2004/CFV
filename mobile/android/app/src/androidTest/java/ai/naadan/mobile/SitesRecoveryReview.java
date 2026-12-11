package ai.naadan.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.cert.Certificate;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import javax.net.ssl.HttpsURLConnection;

/** A mocked 401 must not discard the idempotency identity of an unconfirmed Sites POST. */
final class SitesRecoveryReview {
    static int run(Instrumentation instrumentation, Activity activity) throws Exception {
        if (!activity.getPackageName().endsWith(".quality")) {
            throw new AssertionError("Recovery review requires the isolated quality application");
        }
        OfflineStore offline = new OfflineStore(activity);
        String requestId = UUID.randomUUID().toString();
        JSONObject request =
                new JSONObject()
                        .put("title", "Isolated review")
                        .put("prompt", "Keep this unconfirmed draft")
                        .put("request_id", requestId);
        offline.saveSitesState(
                new JSONObject()
                        .put("title", "Isolated review")
                        .put("prompt", "Keep this unconfirmed draft")
                        .put(
                                "pending",
                                new JSONObject()
                                        .put("path", "/v1/sites")
                                        .put("body", request)
                                        .put("kind", "create")
                                        .put("site_id", "")));
        List<String> sentIds = java.util.Collections.synchronizedList(new ArrayList<>());
        BridgeClient client =
                new BridgeClient(
                        new PairingStore.Pairing("https://127.0.0.1:8765", "T".repeat(43), "a".repeat(64)),
                        null,
                        1000,
                        1000,
                        url -> new RejectedConnection(url, sentIds));
        LinkedBlockingQueue<Boolean> completed = new LinkedBlockingQueue<>();
        AtomicReference<SitesScreen> screen = new AtomicReference<>();
        AtomicReference<View> root = new AtomicReference<>();
        try {
            onMain(
                    instrumentation,
                    () -> {
                        SitesScreen value =
                                new SitesScreen(
                                        new SitesScreen.Host() {
                                            public Activity activity() {
                                                return activity;
                                            }

                                            public BridgeClient client() {
                                                return client;
                                            }

                                            public String identity() {
                                                return "isolated-review";
                                            }

                                            public boolean canStart() {
                                                return true;
                                            }

                                            public void jobChanged() {
                                                completed.offer(Boolean.TRUE);
                                            }

                                            public int background() {
                                                return 0xff212121;
                                            }

                                            public int panel() {
                                                return 0xff2d2f31;
                                            }

                                            public int ink() {
                                                return 0xffececec;
                                            }

                                            public int muted() {
                                                return 0xffa5a5a5;
                                            }

                                            public int line() {
                                                return 0xff55575b;
                                            }
                                        },
                                        offline);
                        screen.set(value);
                        root.set(value.show());
                    });
            require(
                    completed.poll(5, TimeUnit.SECONDS) != null,
                    "Initial mocked Sites refresh did not finish");
            for (int attempt = 0; attempt < 2; attempt++) {
                onMain(
                        instrumentation,
                        () -> {
                            TextView retry =
                                    find(root.get(), activity.getString(R.string.ui_sites_retry_safely));
                            require(retry != null, "A 401 discarded the unconfirmed Sites request");
                            retry.performClick();
                        });
                require(completed.poll(5, TimeUnit.SECONDS) != null, "Mocked Sites retry did not finish");
            }
            onMain(instrumentation, () -> screen.get().hide());
            JSONObject retained = new OfflineStore(activity).sitesState().optJSONObject("pending");
            require(retained != null, "A 401 removed the durable unconfirmed Sites request");
            require(
                    requestId.equals(retained.getJSONObject("body").getString("request_id")),
                    "Credential recovery changed the durable Sites request ID");
            require(
                    sentIds.size() == 2 && sentIds.stream().allMatch(requestId::equals),
                    "Safe retry generated a different Sites request ID");
            return 8 + LayoutReviewChecks.verifyTargets(instrumentation, root.get());
        } finally {
            onMain(
                    instrumentation,
                    () -> {
                        if (screen.get() != null) screen.get().close();
                    });
            client.close();
            offline.clear();
        }
    }

    private static void onMain(Instrumentation instrumentation, Runnable operation) {
        AtomicReference<Throwable> failure = new AtomicReference<>();
        instrumentation.runOnMainSync(
                () -> {
                    try {
                        operation.run();
                    } catch (Throwable error) {
                        failure.set(error);
                    }
                });
        if (failure.get() != null)
            throw new AssertionError("Sites recovery verification failed", failure.get());
    }

    private static TextView find(View view, String text) {
        if (view instanceof TextView && text.equals(((TextView) view).getText().toString()))
            return (TextView) view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int index = 0; index < group.getChildCount(); index++) {
                TextView result = find(group.getChildAt(index), text);
                if (result != null) return result;
            }
        }
        return null;
    }

    private static void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    private static final class RejectedConnection extends HttpsURLConnection {
        private final ByteArrayOutputStream body = new ByteArrayOutputStream();
        private final List<String> sentIds;

        RejectedConnection(URL url, List<String> sentIds) {
            super(url);
            this.sentIds = sentIds;
        }

        @Override
        public OutputStream getOutputStream() {
            return body;
        }

        @Override
        public int getResponseCode() {
            if ("POST".equals(getRequestMethod())) {
                try {
                    sentIds.add(
                            new JSONObject(new String(body.toByteArray(), StandardCharsets.UTF_8))
                                    .getString("request_id"));
                } catch (Exception error) {
                    throw new AssertionError("The mocked Sites POST was not JSON", error);
                }
            }
            return 401;
        }

        @Override
        public InputStream getInputStream() {
            throw new AssertionError("401 must not read a response body");
        }

        @Override
        public InputStream getErrorStream() {
            throw new AssertionError("401 must not read an error body");
        }

        @Override
        public String getCipherSuite() {
            return "TLS_TEST";
        }

        @Override
        public Certificate[] getLocalCertificates() {
            return null;
        }

        @Override
        public Certificate[] getServerCertificates() {
            return null;
        }

        @Override
        public void connect() {}

        @Override
        public void disconnect() {}

        @Override
        public boolean usingProxy() {
            return false;
        }
    }
}
