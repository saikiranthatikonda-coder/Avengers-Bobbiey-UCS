package app.bucs;

/** The AI models the phone can run. The makers' own sampling is livelier but made small models much worse in our comparison: less chance, no penalty for repeated words (it breaks Indian scripts). Every file is pinned: one version, its exact size and its checksum. All three may be used in a product (Apache 2.0). */
final class Models {
    static final class M {
        final String id, name, by, what, file, url, sha; final long bytes; final int gb, room; final boolean gemma; final float temp, topp, presence; final int topk;
        M(String id, String name, String by, String what, String repo, String version, String file, long bytes, String sha, int gb, int room, boolean gemma, float temp, int topk, float topp, float presence) {
            this.id = id; this.name = name; this.by = by; this.what = what; this.file = file; this.url = "https://huggingface.co/" + repo + "/resolve/" + version + "/" + file; this.bytes = bytes; this.sha = sha; this.gb = gb; this.room = room; this.gemma = gemma; this.temp = temp; this.topk = topk; this.topp = topp; this.presence = presence;
        }
        String size() { return bytes < 1_000_000_000 ? Math.round(bytes / 1e6) + " MB" : String.format(java.util.Locale.ROOT, "%.1f GB", bytes / 1e9); }
    }
    static final M[] ALL = {
        new M("light", "LIGHT", "Qwen 3.5 0.8B by Alibaba", "For simple English. Fastest, but it is often wrong.", "unsloth/Qwen3.5-0.8B-GGUF", "6ab461498e2023f6e3c1baea90a8f0fe38ab64d0", "Qwen3.5-0.8B-Q4_0.gguf", 507154688L, "444406ddd926550c724ec18d5120a9d40ded44908a063b0e66e9a7e5464c652c", 4, 2048, false, .3f, 20, .8f, 0),
        new M("standard", "STANDARD", "Qwen 3.5 2B by Alibaba", "Better English and better answers. Weak in Indian languages.", "unsloth/Qwen3.5-2B-GGUF", "f6d5376be1edb4d416d56da11e5397a961aca8ae", "Qwen3.5-2B-Q4_0.gguf", 1214873856L, "cd70221bebaee0503e0f6717e174250cd7825aa88438b3aabec9ad55731d9bb1", 6, 3072, false, .3f, 20, .8f, 0),
        new M("best", "BEST", "Gemma 4 E2B by Google", "The best answers, also in Hindi and Telugu. For newer phones.", "unsloth/gemma-4-E2B-it-qat-GGUF", "66a399f68ddd113b06dff02fca9523e55465d11d", "gemma-4-E2B-it-qat-UD-Q4_K_XL.gguf", 2620370976L, "e531007218dfab990486a5de7676a6932d6ea8dea233d1f698d7c21cf8a16889", 8, 4096, true, .3f, 20, .8f, 0)};
    static M of(String id) { for (M m : ALL) if (m.id.equals(id)) return m; return null; }
    /** Phones are sold with 4, 6, 8 GB and report a little less, because Android keeps some for itself. */
    static boolean fits(M m, long memory) { return memory >= m.gb * 860_000_000L; }
    static M best(long memory) { M r = null; for (M m : ALL) if (fits(m, memory)) r = m; return r; }
    private Models() {}
}
