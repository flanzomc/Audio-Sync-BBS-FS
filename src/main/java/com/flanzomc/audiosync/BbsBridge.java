package com.flanzomc.audiosync;

import com.google.gson.*;
import java.io.File;
import java.lang.reflect.*;
import java.nio.file.*;
import java.util.*;
import java.util.function.Consumer;

/** Uses only BBS-owned symbols; Minecraft's obfuscated names never enter reflection. */
public final class BbsBridge {
    private static final String BBS = "mchorse.bbs_mod.";
    private static final int REVIEW_LIMIT = 10;
    private static final Map<Object, State> STATES = new WeakHashMap<>();
    private static class State {
        Object panel, button, link;
        AudioSync.Job job;
        List<Object> before, undo;
        int generation, jobGeneration, lastCount, requested;
        /** Characters found in the current file: color per character number (index 0 = Character 1). */
        int[] characters = new int[0], undoCharacters = new int[0];
        String status = "Click A, enter how many characters are in this audio (0 = estimate), and Audio Sync colors the voices. X cancels, U undoes, P recolors a character, R fixes a selected section.";
    }
    private static Class<?> type(String name) throws ClassNotFoundException { return Class.forName(BBS + name); }
    private static Object field(Object o, String name) throws ReflectiveOperationException { return o.getClass().getField(name).get(o); }
    private static Object call(Object o, String name) throws ReflectiveOperationException { return o.getClass().getMethod(name).invoke(o); }
    private static Object key(String text) throws ReflectiveOperationException { return type("l10n.keys.IKey").getMethod("raw", String.class).invoke(null, text); }
    private static void tooltip(Object button, String text) throws ReflectiveOperationException { button.getClass().getMethod("tooltip", type("l10n.keys.IKey")).invoke(button, key(text)); }
    @SuppressWarnings("unchecked") private static List<Object> codes(Object editor) throws ReflectiveOperationException { return (List<Object>) call(editor, "getColorCodes"); }
    private static Object makeCode(float start, float end, int color) throws ReflectiveOperationException { return type("audio.ColorCode").getConstructor(float.class, float.class, int.class).newInstance(start, end, color); }
    private static List<Object> copy(List<Object> codes) throws ReflectiveOperationException {
        List<Object> out = new ArrayList<>();
        for (Object c : codes) out.add(makeCode(((Number) field(c,"start")).floatValue(), ((Number) field(c,"end")).floatValue(), ((Number) field(c,"color")).intValue()));
        return out;
    }
    private static boolean same(List<Object> a, List<Object> b) throws ReflectiveOperationException {
        if (a.size() != b.size()) return false;
        for (int i=0;i<a.size();i++) for (String name : List.of("start","end","color")) if (!field(a.get(i),name).equals(field(b.get(i),name))) return false;
        return true;
    }
    private static void clearSelection(Object editor) throws ReflectiveOperationException {
        Method m = type("ui.utility.audio.UIAudioEditor").getDeclaredMethod("setCurrent", type("audio.ColorCode")); m.setAccessible(true); m.invoke(editor, new Object[]{null});
    }
    private static void message(Object editor, String text) {
        State s = STATES.get(editor);
        if (s == null) return;
        s.status = text;
        try {
            tooltip(s.button, text);
            Object overlay = type("ui.framework.elements.overlay.UIMessageOverlayPanel").getConstructor(type("l10n.keys.IKey"), type("l10n.keys.IKey")).newInstance(key("Audio Sync"), key(text));
            show(s, overlay);
        } catch (Exception e) { e.printStackTrace(); }
    }
    private static void show(State s, Object overlay) throws ReflectiveOperationException {
        type("ui.framework.elements.overlay.UIOverlay").getMethod("addOverlay", type("ui.framework.UIContext"), type("ui.framework.elements.overlay.UIOverlayPanel")).invoke(null, call(s.panel,"getContext"), overlay);
    }
    private static void prompt(Object editor, String title, String text, Consumer<String> callback) throws ReflectiveOperationException {
        Object prompt = type("ui.framework.elements.overlay.UIPromptOverlayPanel").getConstructor(type("l10n.keys.IKey"), type("l10n.keys.IKey"), Consumer.class).newInstance(key(title), key(text), callback);
        show(STATES.get(editor), prompt);
    }
    /** BBS 2.7 has an icon toolbar (UIPanelActionBar); older BBS has a plain bar that takes text buttons. */
    private static Object button(Object bar, String label, String hint, Runnable action) throws ReflectiveOperationException {
        Consumer<Object> cb = ignored -> action.run();
        if (bar.getClass().getName().equals(BBS + "ui.dashboard.panels.bar.UIPanelActionBar")) {
            String icon = switch (label) {
                case "A" -> "SOUND";
                case "X" -> "CLOSE";
                case "U" -> "UNDO";
                case "P" -> "USER";
                case "R" -> "REFRESH";
                default -> throw new IllegalArgumentException("Unknown Audio Sync action: " + label);
            };
            Object glyph = type("ui.utils.icons.Icons").getField(icon).get(null);
            Object b = type("ui.framework.elements.buttons.UIIcon").getConstructor(type("ui.utils.icons.Icon"), Consumer.class).newInstance(glyph, cb);
            tooltip(b, label + ": " + hint);
            bar.getClass().getMethod("action", type("ui.framework.elements.buttons.UIIcon")).invoke(bar, b);
            return b;
        }
        Object b = type("ui.framework.elements.buttons.UIButton").getConstructor(type("l10n.keys.IKey"), Consumer.class).newInstance(key(label), cb);
        tooltip(b, hint);
        bar.getClass().getMethod("add", type("ui.framework.elements.IUIElement")).invoke(bar, b);
        return b;
    }
    static String hex(int color) { return String.format("#%06X", color & 0xffffff); }
    static String clock(double seconds) {
        long tenths = Math.round(seconds * 10);
        return String.format("%d:%02d.%d", tenths / 600, (tenths / 10) % 60, tenths % 10);
    }
    public static void attach(Object panel) {
        try {
            Object editor = field(panel,"audioEditor");
            State s = new State(); s.panel = panel; STATES.put(editor,s);
            Object bar;
            try { bar = call(panel, "actions"); }                    // BBS 2.7: icon toolbar
            catch (NoSuchMethodException older) { bar = field(panel, "iconBar"); }   // BBS 2.5: plain bar
            s.button = button(bar,"A",s.status,() -> ask(editor));
            button(bar,"X","Cancel speaker analysis",() -> { if (s.job != null) { s.job.cancel(); s.status="Cancelling analysis..."; } });
            button(bar,"U","Undo the last Audio Sync edit (then use BBS Save)",() -> undo(editor));
            button(bar,"P","Recolor a character in this file",() -> recolor(editor));
            button(bar,"R","Give the selected section to another character",() -> reassign(editor));
        } catch (Exception e) { System.err.println("[Audio Sync] Could not attach BBS controls"); e.printStackTrace(); }
    }
    public static void reset(Object editor) {
        State s = STATES.get(editor); if (s == null) return;
        s.generation++; s.undo = null; s.characters = new int[0]; s.undoCharacters = new int[0]; if (s.job != null) s.job.cancel();
    }
    /** A: ask how many characters there are, then analyze. */
    private static void ask(Object editor) {
        State s = STATES.get(editor);
        try {
            if (AudioSync.BUSY.get()) { message(editor,"Analysis is already running. Use X to cancel; hover A for status."); return; }
            String last = s.lastCount > 0 ? " Last time: " + s.lastCount + "." : "";
            prompt(editor, "How many characters?", "Type how many different characters speak in this audio (1-32). Knowing the number makes the result much more accurate. Type 0 to let Audio Sync estimate it." + last + " Then use BBS Save to keep the colors.", value -> {
                int count;
                try { count = value == null || value.trim().isEmpty() ? 0 : Integer.parseInt(value.trim()); }
                catch (NumberFormatException e) { message(editor, "Please type a whole number from 1 to 32, or 0 to estimate. Click A to try again."); return; }
                if (count < 0 || count > 32) { message(editor, "Please type a whole number from 1 to 32, or 0 to estimate. Click A to try again."); return; }
                start(editor, count);
            });
        } catch (Exception e) { message(editor, e.toString()); }
    }
    private static void start(Object editor, int count) {
        poll(editor);
        State s = STATES.get(editor);
        try {
            if (AudioSync.startupError != null) throw new IllegalStateException(AudioSync.startupError);
            Object link = call(editor,"getAudio");
            if (link == null || !(Boolean) call(editor,"isEditing")) { message(editor,"Open a WAV or OGG audio file first."); return; }
            if (!AudioSync.BUSY.compareAndSet(false,true)) { message(editor,"Analysis is already running. Use X to cancel; hover A for status."); return; }
            try {
                Object provider = type("BBSMod").getMethod("getProvider").invoke(null);
                File file = (File) provider.getClass().getMethod("getFile",type("resources.Link")).invoke(provider,link);
                if (file == null || !file.isFile()) throw new IllegalArgumentException("Use a local audio file from your BBS assets folder.");
                s.before = copy(codes(editor)); s.link = link; s.jobGeneration = s.generation; s.requested = count;
                s.job = AudioSync.analyze(file.toPath().toAbsolutePath(), count);
                s.status = "Analyzing voices locally" + (count > 0 ? " for " + count + " characters" : " (estimating the number of characters)") + "... X cancels. Progress: config/audio-sync/analysis.log";
                tooltip(s.button,s.status);
            } catch (Exception e) { AudioSync.BUSY.set(false); throw e; }
        } catch (Exception e) { message(editor,e.getMessage()); e.printStackTrace(); }
    }
    /** Called on the BBS render thread: no worker ever edits UI or saved data. */
    public static void poll(Object editor) {
        for (Map.Entry<Object,State> entry : new ArrayList<>(STATES.entrySet())) {
            Object target = entry.getKey(); State s = entry.getValue();
            if (s.job == null || !s.job.future.isDone()) continue;
            AudioSync.Job job = s.job; s.job = null;
            try {
                if (job.cancelled || s.generation != s.jobGeneration || !Objects.equals(s.link,call(target,"getAudio"))) { s.status="Analysis cancelled; audio colors were not changed."; tooltip(s.button,s.status); continue; }
                JsonObject result = job.future.get();
                if (!same(s.before,codes(target))) { message(target,"Colors were edited during analysis. Result discarded to preserve your edits. Click A to analyze again."); continue; }
                JsonArray spans = result.getAsJsonArray("segments");
                if (spans.isEmpty()) { message(target,"No speech detected. Existing colors were kept."); continue; }
                List<Object> fresh = new ArrayList<>();
                List<double[]> review = new ArrayList<>(); // {margin, start, end}
                double duration = result.get("duration").getAsDouble();
                for (JsonElement el : spans) {
                    JsonObject span = el.getAsJsonObject(); float start=span.get("start").getAsFloat(), end=span.get("end").getAsFloat();
                    if (!Float.isFinite(start) || !Float.isFinite(end) || start<0 || end<=start || end>duration+0.01) throw new IllegalArgumentException("Invalid timestamps returned by voice engine");
                    fresh.add(makeCode(start,end,span.get("color").getAsInt()));
                    if (span.has("uncertain") && span.get("uncertain").getAsBoolean()) review.add(new double[]{span.has("margin") ? span.get("margin").getAsDouble() : 0, start, end});
                }
                JsonArray speakers = result.getAsJsonArray("speakers");
                int[] colors = new int[speakers.size()];
                for (int i = 0; i < colors.length; i++) colors[i] = speakers.get(i).getAsJsonObject().get("color").getAsInt();
                s.undo=copy(codes(target)); s.undoCharacters = s.characters.clone(); clearSelection(target); codes(target).clear(); codes(target).addAll(fresh);
                s.characters = colors; s.lastCount = colors.length;
                boolean estimated = result.has("estimated") && result.get("estimated").getAsBoolean();
                StringBuilder summary = new StringBuilder();
                summary.append(estimated ? "Estimated " + colors.length + " characters automatically (a best guess; if that is wrong, click A and type the real number)." : "Colored " + colors.length + " characters as requested.")
                       .append(" Detected ").append(fresh.size()).append(" speaking sections. Use BBS Save to keep the colors. U undoes, P recolors a character, R fixes a selected section.\n\n");
                for (JsonElement el : speakers) {
                    JsonObject p=el.getAsJsonObject();
                    summary.append(p.get("name").getAsString()).append(": ").append(hex(p.get("color").getAsInt())).append(" (").append(Math.round(p.get("seconds").getAsDouble())).append(" s of speech)\n");
                }
                if (result.has("warnings")) for (JsonElement w : result.getAsJsonArray("warnings")) summary.append(w.getAsString()).append('\n');
                if (!review.isEmpty()) {
                    review.sort(Comparator.comparingDouble(a -> a[0]));
                    List<double[]> shown = new ArrayList<>(review.subList(0, Math.min(REVIEW_LIMIT, review.size())));
                    shown.sort(Comparator.comparingDouble(a -> a[1]));
                    summary.append("\nLeast sure sections, worth a quick look:\n");
                    for (double[] r : shown) summary.append(clock(r[1])).append(" - ").append(clock(r[2])).append('\n');
                    summary.append("These are only the most doubtful ones; other sections can still be wrong.");
                }
                message(target,summary.toString());
            } catch (Exception e) { message(target,"Analysis could not be applied: "+(e.getCause()==null ? e.getMessage() : e.getCause().getMessage())); e.printStackTrace(); }
            finally { AudioSync.BUSY.set(false); }
        }
    }
    private static void undo(Object editor) {
        State s=STATES.get(editor);
        try {
            if (AudioSync.BUSY.get()) { message(editor,"Cancel or finish analysis before undoing."); return; }
            if (s.undo==null) { message(editor,"There is no Audio Sync edit to undo for this file."); return; }
            clearSelection(editor); codes(editor).clear(); codes(editor).addAll(copy(s.undo)); s.undo=null; s.characters = s.undoCharacters;
            message(editor,"Previous colors restored. Use BBS Save if you already saved the generated colors.");
        } catch(Exception e) { message(editor,e.toString()); }
    }
    private static String roster(State s) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < s.characters.length; i++) out.append(i + 1).append(" = Character ").append(i + 1).append(' ').append(hex(s.characters[i])).append('\n');
        return out.toString();
    }
    /** P: "number | #RRGGBB" recolors one character everywhere in this file. */
    private static void recolor(Object editor) {
        State s=STATES.get(editor);
        try {
            if (AudioSync.BUSY.get()) { message(editor,"Finish or cancel analysis before recoloring."); return; }
            if (s.characters.length == 0) { message(editor,"Click A to analyze this audio first."); return; }
            prompt(editor, "Recolor a character", "Enter: character number | #RRGGBB   (example: 2 | #FF8800)\nThe change applies to this file only. Use BBS Save afterwards.\n" + roster(s), value -> editRecolor(editor, value));
        } catch(Exception e) { message(editor,e.toString()); }
    }
    private static void editRecolor(Object editor, String text) {
        try {
            State s=STATES.get(editor);
            if (AudioSync.BUSY.get()) throw new IllegalStateException("Wait for analysis to finish.");
            String[] parts = text.split("\\|", -1);
            if (parts.length != 2 || !parts[1].trim().matches("#[0-9a-fA-F]{6}")) throw new IllegalArgumentException("Use: character number | #RRGGBB");
            int index = Integer.parseInt(parts[0].trim()) - 1;
            if (index < 0 || index >= s.characters.length) throw new IllegalArgumentException("Unknown character number.");
            int color = Integer.parseInt(parts[1].trim().substring(1), 16), old = s.characters[index];
            for (int i = 0; i < s.characters.length; i++) if (i != index && s.characters[i] == color) throw new IllegalArgumentException("That color belongs to another character. Choose a different color.");
            s.undo = copy(codes(editor)); s.undoCharacters = s.characters.clone();
            for (Object code : codes(editor)) if (((Number) field(code,"color")).intValue() == old) code.getClass().getField("color").setInt(code, color);
            s.characters[index] = color; clearSelection(editor);
            message(editor,"Character " + (index + 1) + " is now " + hex(color) + ". Use BBS Save to save this file's colors.");
        } catch (NumberFormatException e) { message(editor,"Use: character number | #RRGGBB"); }
        catch (Exception e) { message(editor,e.getMessage()); }
    }
    /** R: give the currently selected section to another character. */
    private static void reassign(Object editor) {
        State s=STATES.get(editor);
        try {
            if (AudioSync.BUSY.get()) { message(editor,"Finish or cancel analysis before editing."); return; }
            if (s.characters.length == 0) { message(editor,"Click A to analyze this audio first."); return; }
            prompt(editor, "Assign character", "Select a colored section first, then enter the character number for it.\n" + roster(s), value -> editReassign(editor, value));
        } catch(Exception e) { message(editor,e.toString()); }
    }
    private static void editReassign(Object editor, String text) {
        try {
            State s=STATES.get(editor);
            if (AudioSync.BUSY.get()) throw new IllegalStateException("Wait for analysis to finish.");
            int index = Integer.parseInt(text.trim()) - 1;
            if (index < 0 || index >= s.characters.length) throw new IllegalArgumentException("Unknown character number.");
            Field current = type("ui.utility.audio.UIAudioEditor").getDeclaredField("current"); current.setAccessible(true); Object selected = current.get(editor);
            if (selected == null) throw new IllegalArgumentException("Select a colored section first, then click R.");
            s.undo = copy(codes(editor)); s.undoCharacters = s.characters.clone(); selected.getClass().getField("color").setInt(selected, s.characters[index]); clearSelection(editor);
            message(editor,"Section given to Character " + (index + 1) + ". Use BBS Save to save this file's colors.");
        } catch (NumberFormatException e) { message(editor,"Type just the character number."); }
        catch (Exception e) { message(editor,e.getMessage()); }
    }
}
