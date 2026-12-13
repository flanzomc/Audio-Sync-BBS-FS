package com.flanzomc.audiosync;

import com.google.gson.*;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.loader.api.FabricLoader;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;

public final class AudioSync implements ClientModInitializer {
    public static final Gson JSON = new GsonBuilder().setPrettyPrinting().create();
    public static final AtomicBoolean BUSY = new AtomicBoolean();
    public static final ExecutorService WORKER = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "Audio-Sync-voice-analysis"); t.setDaemon(true); return t;
    });
    public static final int ENGINE_VERSION = 4;
    public static Path root;
    public static String startupError;
    public static class Config {
        public String python = "";
        public int engineVersion = ENGINE_VERSION;
        public int maxSpeakers = 10;
        public int timeoutMinutes = 30;
    }
    @Override public void onInitializeClient() {
        root = FabricLoader.getInstance().getConfigDir().resolve("audio-sync");
        try {
            Files.createDirectories(root.resolve("backend"));
            for (String name : List.of("analyze.py", "diarization.py", "setup_backend.py", "requirements.txt", "Setup-Windows.cmd", "setup-unix.sh")) {
                try (InputStream in = AudioSync.class.getResourceAsStream("/backend/" + name)) {
                    if (in == null) throw new IOException("Missing bundled backend: " + name);
                    Files.copy(in, root.resolve("backend").resolve(name), StandardCopyOption.REPLACE_EXISTING);
                }
            }
            Path configFile = root.resolve("config.json");
            if (!Files.exists(configFile)) atomicJson(configFile, JSON.toJsonTree(new Config()));
            else {
                JsonObject saved = JsonParser.parseString(Files.readString(configFile)).getAsJsonObject();
                if (!saved.has("engineVersion") || saved.get("engineVersion").getAsInt() < ENGINE_VERSION) {
                    // Version 4 replaced the voice engine. Keep the previous settings for
                    // inspection, then drop the ones that no longer exist.
                    Path backup = Files.createTempFile(root, "config-before-v4-", ".json");
                    Files.copy(configFile, backup, StandardCopyOption.REPLACE_EXISTING);
                    for (String old : List.of("clusterDistance", "profileSimilarity", "speakers")) saved.remove(old);
                    if (!saved.has("maxSpeakers")) saved.addProperty("maxSpeakers", 10);
                    saved.addProperty("engineVersion", ENGINE_VERSION);
                    atomicJson(configFile, saved);
                }
            }
        } catch (Exception e) { startupError = e.toString(); e.printStackTrace(); }
    }
    public static Config config() throws IOException {
        try (Reader r = Files.newBufferedReader(root.resolve("config.json"))) {
            Config c = JSON.fromJson(r, Config.class);
            if (c == null || c.maxSpeakers < 2 || c.maxSpeakers > 32 || c.timeoutMinutes < 1) throw new IOException("Invalid config.json settings");
            return c;
        }
    }
    public static void atomicJson(Path path, JsonElement data) throws IOException {
        Path temp = Files.createTempFile(path.getParent(), ".audio-sync-", ".tmp");
        try {
            Files.writeString(temp, JSON.toJson(data), StandardCharsets.UTF_8);
            try { Files.move(temp, path, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE); }
            catch (AtomicMoveNotSupportedException e) { Files.move(temp, path, StandardCopyOption.REPLACE_EXISTING); }
        } finally { Files.deleteIfExists(temp); }
    }
    public static final class Job {
        public volatile Process process;
        public volatile boolean cancelled;
        public Future<JsonObject> future;
        public void cancel() { cancelled = true; Process p = process; if (p != null) p.destroyForcibly(); }
    }
    private static boolean windows() { return System.getProperty("os.name").toLowerCase(Locale.ROOT).contains("win"); }
    /** speakers = 0 asks the engine to estimate how many characters there are. */
    public static Job analyze(Path audio, int speakers) throws IOException {
        Config c = config();
        Path backend = root.resolve("backend");
        Path python = backend.resolve(".venv").resolve(windows() ? "Scripts/python.exe" : "bin/python");
        boolean custom = c.python != null && !c.python.isBlank();
        String executable = custom ? c.python : python.toString();
        Path setup = backend.resolve(windows() ? "Setup-Windows.cmd" : "setup-unix.sh");
        if (!custom && !Files.isRegularFile(python)) throw new IOException("Voice engine is not installed. Run " + setup + " once (about a minute, no account needed), then click A again. Python 3.10, 3.11 or 3.12 is required.");
        if (!Files.isRegularFile(backend.resolve("models/titanet_small.onnx")) || !Files.isRegularFile(backend.resolve("models/silero_vad.onnx")))
            throw new IOException("The voice engine needs a one-time update for this version. Run " + setup + " again (about a minute), then click A again.");
        final int maxSpeakers = c.maxSpeakers;
        Job job = new Job();
        job.future = WORKER.submit(() -> {
            Path result = Files.createTempFile(root, "result-", ".json");
            try {
                if (job.cancelled) throw new CancellationException();
                List<String> command = new ArrayList<>(List.of(executable, backend.resolve("analyze.py").toString(), "--audio", audio.toString(), "--output", result.toString(), "--speakers", Integer.toString(speakers), "--max-speakers", Integer.toString(maxSpeakers)));
                ProcessBuilder pb = new ProcessBuilder(command).redirectErrorStream(true).redirectOutput(root.resolve("analysis.log").toFile());
                pb.environment().put("PYTHONUNBUFFERED", "1");
                job.process = pb.start();
                if (job.cancelled) job.process.destroyForcibly();
                if (!job.process.waitFor(c.timeoutMinutes, TimeUnit.MINUTES)) {
                    job.process.destroyForcibly(); throw new IOException("Analysis timed out; see " + root.resolve("analysis.log"));
                }
                if (job.cancelled) throw new CancellationException();
                if (job.process.exitValue() != 0) throw new IOException("Voice analysis failed. See " + root.resolve("analysis.log"));
                try (Reader r = Files.newBufferedReader(result)) { return JsonParser.parseReader(r).getAsJsonObject(); }
            } finally { if (job.process != null && job.process.isAlive()) job.process.destroyForcibly(); Files.deleteIfExists(result); }
        });
        return job;
    }
}
