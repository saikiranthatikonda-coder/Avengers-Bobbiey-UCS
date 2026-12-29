// The AI on the phone: one model, one conversation, one thread that calls. Everything that can be decided in Java is decided there
// (Chat.java); this file only loads, reads and writes tokens. Only stop() and progress() may come from another thread.
#include <jni.h>
#include <atomic>
#include <string>
#include <vector>
#include "llama.h"
#include "ggml-backend.h"
#ifdef __ANDROID__
#include <android/log.h>
#endif

static llama_model *model;
static llama_context *ctx;
static llama_sampler *smpl;
static llama_batch_ext *batch;
static int used, state;                       // state: 0 goes on, 1 the answer is complete, 2 stopped, 3 no room or a mistake
static bool ready;                            // there is something to choose the next token from
static std::atomic<bool> halt{false};
static std::atomic<float> part{0};
static std::string said;                      // the last mistake llama.cpp named

static void log(ggml_log_level level, const char *text, void *) {
    if (level == GGML_LOG_LEVEL_ERROR) { said = text; while (!said.empty() && said.back() == '\n') said.pop_back(); }
#ifdef __ANDROID__
    if (level >= GGML_LOG_LEVEL_WARN && level != GGML_LOG_LEVEL_CONT) __android_log_write(level == GGML_LOG_LEVEL_ERROR ? ANDROID_LOG_ERROR : ANDROID_LOG_WARN, "bucs-ai", text);
#endif
}
static std::string str(JNIEnv *e, jstring s) { const char *c = e->GetStringUTFChars(s, nullptr); std::string r = c ? c : ""; if (c) e->ReleaseStringUTFChars(s, c); return r; }

static void shut() {
    if (batch) { llama_batch_ext_free(batch); batch = nullptr; }
    if (smpl) { llama_sampler_free(smpl); smpl = nullptr; }
    if (ctx) { llama_free(ctx); ctx = nullptr; }
    if (model) { llama_model_free(model); model = nullptr; }
    used = 0; ready = false; part = 0;
}
static jstring fail(JNIEnv *e, const char *what) { std::string s = std::string(what) + (said.empty() ? "" : ": " + said); for (char &c : s) if ((unsigned char) c > 126) c = '?'; shut(); return e->NewStringUTF(s.c_str()); }

// llama_process keeps what it had done when it is stopped in the middle, so after 2 or 3 Java clears the memory.
static int eat(const llama_token *t, int n) {
    const int step = (int) llama_n_batch(ctx);
    if (used + n > (int) llama_n_ctx(ctx)) return 3;
    for (int i = 0; i < n; i += step) {
        if (halt) return 2;
        int k = n - i < step ? n - i : step;
        llama_batch_ext_clear(batch);
        for (int j = 0; j < k; j++) {
            int at = llama_batch_ext_add_token(batch, 0, t[i + j]); llama_pos pos = used + j;
            if (at < 0 || !llama_batch_ext_set_pos(batch, at, &pos) || !llama_batch_ext_set_output_logits(batch, at, i + j == n - 1)) return 3;
        }
        int r = llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch);
        if (r != 0) return r == 2 ? 2 : 3;
        used += k;
    }
    ready = true;
    return 0;
}

extern "C" {
// safe: 0 = the fastest code this processor can run; 2 = the same without a second copy of the weights (little memory free); 1 = the oldest code, also without it (after a crash)
JNIEXPORT jstring JNICALL Java_app_bucs_Engine_open(JNIEnv *e, jclass, jstring libs, jstring file, jint room, jint threads, jint safe, jboolean lazy, jfloat temp, jint topk, jfloat topp, jfloat presence, jint seed) {
    static bool once;
    shut(); said.clear(); halt = false;
    if (!once) {
        llama_log_set(log, nullptr);
        std::string dir = str(e, libs);
#if defined(__ANDROID__) && defined(__aarch64__)
        if (safe == 1) ggml_backend_load((dir + "/libggml-cpu-android_armv8.0_1.so").c_str());
#elif defined(__x86_64__)
        if (safe == 1) ggml_backend_load((dir + "/libggml-cpu-x64.so").c_str());
#endif
        if (ggml_backend_dev_count() == 0) ggml_backend_load_all_from_path(dir.c_str());
        if (ggml_backend_dev_count() == 0) return fail(e, "no code for this processor");
        llama_backend_init();
        once = true;
    }
    llama_model_params m = llama_model_default_params();
    m.n_gpu_layers = 0;
    m.load_mode = LLAMA_LOAD_MODE_MMAP;
    if (lazy) m.lazy_mode = LLAMA_LAZY_MODE_ON;
    m.use_extra_bufts = !safe;
    m.progress_callback = [](float p, void *) { part = p; return !halt.load(); };
    model = llama_model_load_from_file(str(e, file).c_str(), m);
    if (!model) return fail(e, halt ? "stopped" : "the model did not load");
    llama_context_params c = llama_context_default_params();
    c.n_ctx = room; c.n_batch = 256; c.n_ubatch = 256; c.n_seq_max = 1; c.n_threads = c.n_threads_batch = threads; c.no_perf = true;
    c.abort_callback = [](void *) { return halt.load(); };
    ctx = llama_init_from_model(model, c);
    if (!ctx) return fail(e, "no memory for a conversation");
    batch = llama_batch_ext_init(ctx);
    smpl = llama_sampler_chain_init(llama_sampler_chain_default_params());
    if (presence != 0) llama_sampler_chain_add(smpl, llama_sampler_init_penalties(llama_vocab_n_tokens(llama_model_get_vocab(model)), 256, 1, 0, presence));
    if (temp <= 0) llama_sampler_chain_add(smpl, llama_sampler_init_greedy());
    else {
        llama_sampler_chain_add(smpl, llama_sampler_init_top_k(topk));
        llama_sampler_chain_add(smpl, llama_sampler_init_top_p(topp, 1));
        llama_sampler_chain_add(smpl, llama_sampler_init_temp(temp));
        llama_sampler_chain_add(smpl, llama_sampler_init_dist(seed < 0 ? LLAMA_DEFAULT_SEED : (uint32_t) seed));
    }
    part = 1;
    return nullptr;
}
JNIEXPORT jfloat JNICALL Java_app_bucs_Engine_progress(JNIEnv *, jclass) { return part; }
JNIEXPORT void JNICALL Java_app_bucs_Engine_stop(JNIEnv *, jclass, jboolean on) { halt = on; }
JNIEXPORT void JNICALL Java_app_bucs_Engine_close(JNIEnv *, jclass) { shut(); }
JNIEXPORT void JNICALL Java_app_bucs_Engine_threads(JNIEnv *, jclass, jint n) { if (ctx) llama_set_n_threads(ctx, n, n); }
JNIEXPORT jint JNICALL Java_app_bucs_Engine_used(JNIEnv *, jclass) { return used; }
JNIEXPORT jint JNICALL Java_app_bucs_Engine_state(JNIEnv *, jclass) { return state; }
JNIEXPORT void JNICALL Java_app_bucs_Engine_clear(JNIEnv *, jclass) { if (ctx) llama_memory_clear(llama_get_memory(ctx), true); used = 0; ready = false; }

// special: the text is one of our own marks. What a person wrote always comes with false, so it can't pretend to be a mark.
JNIEXPORT jintArray JNICALL Java_app_bucs_Engine_tokens(JNIEnv *e, jclass, jbyteArray text, jboolean special, jboolean first) {
    int n = e->GetArrayLength(text); std::string s(n, 0); if (n) e->GetByteArrayRegion(text, 0, n, (jbyte *) &s[0]);
    if (!model) return e->NewIntArray(0);
    const llama_vocab *v = llama_model_get_vocab(model); std::vector<llama_token> t(n + 8);
    int k = llama_tokenize(v, s.data(), n, t.data(), (int) t.size(), first, special);
    if (k < 0 && k != INT32_MIN) { t.resize(-k); k = llama_tokenize(v, s.data(), n, t.data(), (int) t.size(), first, special); }
    if (k < 0) k = 0;
    jintArray r = e->NewIntArray(k); if (r && k) e->SetIntArrayRegion(r, 0, k, t.data()); return r;
}
JNIEXPORT jint JNICALL Java_app_bucs_Engine_eat(JNIEnv *e, jclass, jintArray a) {
    int n = e->GetArrayLength(a); std::vector<llama_token> t(n); if (n) e->GetIntArrayRegion(a, 0, n, t.data());
    if (!ctx) return state = 3;
    llama_sampler_reset(smpl);
    return state = eat(t.data(), n);
}
// The next piece of the answer as bytes (a letter may be cut in the middle); null when it is over: state() says why.
JNIEXPORT jbyteArray JNICALL Java_app_bucs_Engine_next(JNIEnv *e, jclass) {
    if (!ctx || !ready) { state = 3; return nullptr; }
    if (halt) { state = 2; return nullptr; }
    const llama_vocab *v = llama_model_get_vocab(model);
    llama_token t = llama_sampler_sample(smpl, ctx, -1);
    if (llama_vocab_is_eog(v, t)) { state = 1; return nullptr; }
    std::string s(64, 0); int k = llama_token_to_piece(v, t, &s[0], (int) s.size(), 0, false);
    if (k < 0) { s.resize(-k); k = llama_token_to_piece(v, t, &s[0], (int) s.size(), 0, false); }
    state = eat(&t, 1);
    if (state != 0) return nullptr;
    jbyteArray r = e->NewByteArray(k > 0 ? k : 0); if (r && k > 0) e->SetByteArrayRegion(r, 0, k, (const jbyte *) s.data()); return r;
}
JNIEXPORT jstring JNICALL Java_app_bucs_Engine_info(JNIEnv *e, jclass) { return e->NewStringUTF(llama_print_system_info()); }
}
