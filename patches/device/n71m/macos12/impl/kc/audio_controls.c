/*
 * N71m 音频控件与音量键（kc/audio_controls.py），移植自 t7001/macos12/impl/kc/audio_controls.c。
 *
 * - Speaker（CS35L19 单扬声器功放）：标 "is private"，交给 macOS 自带的 MacAudio.driver 做数字音量（-63.5..0 dB），
 *   配套单声道 DSP 调音见 rootfs.speaker_dsp；同时隐藏功放 I/V 回采输入流与输入控件。
 * - Codec（CS42L71 耳机口/麦克风）：删掉 305/308 空音量控件，将 306/307 挪到主元素 0；
 *   N71m 的 CS42L71 306 原生范围为 0..62 对应 -50..+12 dB（1 dB/档），这里收窄到 -50..0 dB（0..50）防满格削波；
 *   输入数据源（369）按耳机插拔（300）自动在内置麦克风/外置麦克风之间切换，没插耳机时隐藏耳机输出流。
 * - 音量键：AppleM68Buttons 的 DeviceUsagePairs 只有 Telephony（11/1），在 IOHIDEventService::start
 *   补一对 Consumer Control（0x0C/1），macOS HID 即可正常翻译实体音量键。
 */
#pragma clang attribute push (__attribute__((minsize)), apply_to = function)
typedef unsigned char uint8_t;
typedef unsigned int uint32_t;
typedef unsigned long long uint64_t;
typedef long long int64_t;

#define kIOReturnSuccess 0
#define PASS 0ULL

#define FOURCC(a, b, c, d) (((uint32_t)(a) << 24) | ((uint32_t)(b) << 16) | ((uint32_t)(c) << 8) | (uint32_t)(d))

extern void *ZN12OSDictionary12withCapacityEj(uint32_t);
extern int ZN12OSDictionary9setObjectEPKcPK15OSMetaClassBase(void *, const char *, const void *);
extern void *ZN8OSNumber10withNumberEyj(uint64_t, uint32_t);
extern void *ZN7OSArray12withCapacityEj(uint32_t);
extern int ZN7OSArray9setObjectEPK15OSMetaClassBase(void *, const void *);
extern void ZNK8OSObject7releaseEv(const void *);
extern void *ZNK15IORegistryEntry11getPropertyEPKc(const void *, const char *);
extern int ZNK8OSString9isEqualToEPKc(const void *, const char *);
extern const void *ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(const void *, const void *);
extern char ZN8OSString10gMetaClassE[];
extern char ZN7OSArray10gMetaClassE[];
extern char ZN8OSNumber10gMetaClassE[];
extern char ZN12OSDictionary10gMetaClassE[];
extern void *ZNK12OSDictionary9getObjectEPKc(const void *, const char *);
extern uint32_t ZNK8OSNumber18unsigned32BitValueEv(const void *);
extern uint32_t ZNK7OSArray8getCountEv(const void *);
extern void *ZNK7OSArray9getObjectEj(const void *, uint32_t);
extern void ZN7OSArray12removeObjectEj(void *, uint32_t);
extern void *ZN8OSString11withCStringEPKc(const char *);
extern int ZN15IORegistryEntry11setPropertyEPKcS1_(void *, const char *, const char *);
extern void ZN7OSArray15flushCollectionEv(void *);
extern int ZN15IORegistryEntry11setPropertyEPKcP8OSObject(void *, const char *, void *);
extern int ZN15IORegistryEntry11setPropertyEPKcyj(void *, const char *, uint64_t, uint32_t);
extern int ZN15IORegistryEntry11setPropertyEPKcb(void *, const char *, int);
extern void ZN15IORegistryEntry14removePropertyEPKc(void *, const char *);
extern int REQUEST_CONFIG_CHANGE(void *device, uint32_t type, uint32_t arg, uint64_t a, uint64_t b);
extern int PUBLISH_CONTROLS(void *device, void *unused);
extern int SET_CONTROL_VALUES(void *device, const uint32_t *in, void *out, uint64_t size, uint64_t *outSize);

static void put(void *dict, const char *key, uint64_t value, uint32_t bits)
{
	void *number = ZN8OSNumber10withNumberEyj(value, bits);

	if (number != 0) {
		ZN12OSDictionary9setObjectEPKcPK15OSMetaClassBase(dict, key, number);
		ZNK8OSObject7releaseEv(number);
	}
}

static void set_range(void *control, int64_t start_db, uint64_t db_step_q32, uint32_t start_int, uint32_t steps)
{
	void *range = ZN12OSDictionary12withCapacityEj(4);
	void *ranges = ZN7OSArray12withCapacityEj(1);

	if (range && ranges) {
		put(range, "start db value", (uint64_t)(start_db << 32), 64);
		put(range, "start int value", start_int, 32);
		put(range, "db per step", db_step_q32, 64);
		put(range, "integer steps", steps, 32);
		ZN7OSArray9setObjectEPK15OSMetaClassBase(ranges, range);
		ZN12OSDictionary9setObjectEPKcPK15OSMetaClassBase(control, "range map", ranges);
	}
	if (ranges) {
		ZNK8OSObject7releaseEv(ranges);
	}
	if (range) {
		ZNK8OSObject7releaseEv(range);
	}
}

static int uid_is(void *device, const char *name)
{
	void *uid = ZNK15IORegistryEntry11getPropertyEPKc(device, "device UID");

	uid = (void *)ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(uid, ZN8OSString10gMetaClassE);
	return uid != 0 && ZNK8OSString9isEqualToEPKc(uid, name);
}

static uint32_t number_of(void *dict, const char *key)
{
	void *n = ZNK12OSDictionary9getObjectEPKc(dict, key);

	n = (void *)ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(n, ZN8OSNumber10gMetaClassE);
	return n ? ZNK8OSNumber18unsigned32BitValueEv(n) : 0xffffffff;
}

static void *dict_at(void *array, uint32_t i)
{
	return (void *)ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(
		ZNK7OSArray9getObjectEj(array, i), ZN12OSDictionary10gMetaClassE);
}

static void put_string(void *dict, const char *key, const char *value)
{
	void *string = ZN8OSString11withCStringEPKc(value);

	if (string != 0) {
		ZN12OSDictionary9setObjectEPKcPK15OSMetaClassBase(dict, key, string);
		ZNK8OSObject7releaseEv(string);
	}
}

static uint32_t jack_state(void *controls);

static void rename_sources(void *control, uint32_t jack)
{
	uint32_t keep = jack == 1 ? FOURCC('e', 'm', 'i', 'c') : FOURCC('i', 'm', 'i', 'c');
	void *items = (void *)ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(
		ZNK12OSDictionary9getObjectEPKc(control, "selectors"), ZN7OSArray10gMetaClassE);
	uint32_t i = items ? ZNK7OSArray8getCountEv(items) : 0;

	while (i-- > 0) {
		void *item = dict_at(items, i);
		uint32_t value = item ? number_of(item, "value") : 0xffffffff;

		if (value != keep) {
			ZN7OSArray12removeObjectEj(items, i);
		} else if (value == FOURCC('e', 'm', 'i', 'c')) {
			put_string(item, "name", "外置麦克风");
		} else if (value == FOURCC('i', 'm', 'i', 'c')) {
			put_string(item, "name", "iPhone麦克风");
		}
	}
}

static void fix_speaker(void *controls)
{
	uint32_t i = ZNK7OSArray8getCountEv(controls);

	while (i-- > 0) {
		void *control = dict_at(controls, i);

		if (control && number_of(control, "scope") == FOURCC('i', 'n', 'p', 't')) {
			ZN7OSArray12removeObjectEj(controls, i);
		}
	}
}

static void fix_codec(void *controls)
{
	uint32_t i = ZNK7OSArray8getCountEv(controls);

	while (i-- > 0) {
		void *control = dict_at(controls, i);
		uint32_t id = control ? number_of(control, "control ID") : 0;

		if (id == 305 || id == 308) {
			ZN7OSArray12removeObjectEj(controls, i);
		} else if (id == 306 || id == 307) {
			put(control, "element", 0, 32);
		}
		if (id == 306) {
			/* CS42L71 原生 0..62 为 -50..+12 dB（1 dB/档）；收窄到 -50..0 dB（0..50） */
			set_range(control, -50, 1ULL << 32, 0, 50);
		}
		if (id == 369) {
			rename_sources(control, jack_state(controls) == 1);
		}
	}
}

#define JACK_CONTROL_ID 300
#define JACK_UNKNOWN 0xffffffff

static void *find_control(void *controls, uint32_t id)
{
	uint32_t i = ZNK7OSArray8getCountEv(controls);

	while (i-- > 0) {
		void *control = dict_at(controls, i);

		if (control && number_of(control, "control ID") == id) {
			return control;
		}
	}
	return 0;
}

static uint32_t jack_state(void *controls)
{
	void *control = find_control(controls, JACK_CONTROL_ID);

	return control ? number_of(control, "value") != 0 : JACK_UNKNOWN;
}

#define SOURCE_CONTROL_ID 369

static void select_source(void *device, uint32_t jack)
{
	uint32_t in[2] = { SOURCE_CONTROL_ID, jack == 1 ? FOURCC('e', 'm', 'i', 'c') : FOURCC('i', 'm', 'i', 'c') };
	uint64_t none = 0;

	SET_CONTROL_VALUES(device, in, 0, sizeof(in), &none);
}

static uint32_t saved_jack(void *device)
{
	void *n = ZNK15IORegistryEntry11getPropertyEPKc(device, "refract jack");

	n = (void *)ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(n, ZN8OSNumber10gMetaClassE);
	return n ? ZNK8OSNumber18unsigned32BitValueEv(n) : JACK_UNKNOWN;
}

static void *array_property(void *device, const char *key)
{
	return (void *)ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(
		ZNK15IORegistryEntry11getPropertyEPKc(device, key), ZN7OSArray10gMetaClassE);
}

static void codec_name(void *device, uint32_t jack)
{
	ZN15IORegistryEntry11setPropertyEPKcS1_(device, "device name", jack == 1 ? "外置耳机" : "iPhone麦克风");
}

static void apply_outputs(void *device, uint32_t jack)
{
	codec_name(device, jack);
	if (jack == 0) {
		void *outputs = array_property(device, "output streams");

		if (outputs != 0 && ZNK7OSArray8getCountEv(outputs) != 0) {
			void *none = ZN7OSArray12withCapacityEj(1);

			if (none != 0) {
				ZN15IORegistryEntry11setPropertyEPKcP8OSObject(device, "refract output streams", outputs);
				ZN15IORegistryEntry11setPropertyEPKcP8OSObject(device, "output streams", none);
				ZNK8OSObject7releaseEv(none);
			}
		}
	} else if (jack == 1) {
		void *saved = array_property(device, "refract output streams");

		if (saved != 0) {
			ZN15IORegistryEntry11setPropertyEPKcP8OSObject(device, "output streams", saved);
			ZN15IORegistryEntry14removePropertyEPKc(device, "refract output streams");
		}
	}
}

static void track_jack(void *device, void *controls)
{
	uint32_t jack = jack_state(controls), prev = saved_jack(device);

	if (jack == JACK_UNKNOWN || prev != JACK_UNKNOWN) {
		return;
	}
	ZN15IORegistryEntry11setPropertyEPKcyj(device, "refract jack", jack, 32);
	if (array_property(device, "output streams") != 0 || array_property(device, "refract output streams") != 0) {
		apply_outputs(device, jack);
		REQUEST_CONFIG_CHANGE(device, FOURCC('r', 'f', 'j', 'k'), 0, 0, 0);
	}
}

void refract_jack(void *device)
{
	void *controls = array_property(device, "controls");
	uint32_t jack = controls ? jack_state(controls) : JACK_UNKNOWN;

	if (!uid_is(device, "Codec") || jack == JACK_UNKNOWN || jack == saved_jack(device)) {
		return;
	}
	ZN15IORegistryEntry11setPropertyEPKcyj(device, "refract jack", jack, 32);
	apply_outputs(device, jack);
	select_source(device, jack);
	PUBLISH_CONTROLS(device, 0);
	REQUEST_CONFIG_CHANGE(device, FOURCC('r', 'f', 'j', 'k'), 0, 0, 0);
}

void refract_spk_publish(void *device, void *controls)
{
	if (controls != 0 && uid_is(device, "Codec")) {
		fix_codec(controls);
		track_jack(device, controls);
	}
	if (controls != 0 && uid_is(device, "Speaker")) {
		fix_speaker(controls);
	}
}

void refract_spk_init(void *device)
{
	void *controls = ZNK15IORegistryEntry11getPropertyEPKc(device, "controls");

	refract_spk_publish(device, (void *)ZN15OSMetaClassBase12safeMetaCastEPKS_PK11OSMetaClass(controls, ZN7OSArray10gMetaClassE));
	if (uid_is(device, "Speaker")) {
		ZN15IORegistryEntry11setPropertyEPKcS1_(device, "device name", "iPhone扬声器");
		ZN15IORegistryEntry11setPropertyEPKcb(device, "is private", 1);
	} else if (uid_is(device, "Codec")) {
		codec_name(device, saved_jack(device));
	}
}

void refract_streams(void *device, void *inputs)
{
	if (uid_is(device, "Speaker")) {
		if (inputs != 0) {
			ZN7OSArray15flushCollectionEv(inputs);
		}
	}
	if (uid_is(device, "Codec") && saved_jack(device) == 0) {
		apply_outputs(device, 0);
	}
}

uint64_t refract_spk_set(void *device, uint32_t id, uint32_t value, uint32_t *out)
{
	if (uid_is(device, "Codec") && ZNK15IORegistryEntry11getPropertyEPKc(device, "refract source") == 0) {
		ZN15IORegistryEntry11setPropertyEPKcyj(device, "refract source", 1, 32);
		select_source(device, saved_jack(device));
	}
	return PASS;
}

void *refract_usage_pairs(void *service, void *pairs)
{
	void *cls = ZNK15IORegistryEntry11getPropertyEPKc(service, "IOClass");
	void *pair;

	if (pairs == 0 || cls == 0 || !ZNK8OSString9isEqualToEPKc(cls, "AppleM68Buttons") || ZNK7OSArray8getCountEv(pairs) != 1) {
		return pairs;
	}
	pair = ZN12OSDictionary12withCapacityEj(2);
	if (pair != 0) {
		put(pair, "DeviceUsagePage", 0x0c, 32);
		put(pair, "DeviceUsage", 1, 32);
		ZN7OSArray9setObjectEPK15OSMetaClassBase(pairs, pair);
		ZNK8OSObject7releaseEv(pair);
	}
	return pairs;
}

#pragma clang attribute pop
