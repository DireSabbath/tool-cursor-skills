> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

مهارتا Cursor للتعامل مع GitHub عندما يكون مسار git المعتاد مسدودًا أو عندما يكون الاستنساخ الكامل غير ضروري. كلتاهما تعتمدان على GitHub REST API بدلًا من نقل git.

| المهارة | المجلد | الوظيفة |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | ينشئ المستودع ويرفع الملفات عبر الـ API عندما يفشل `git push` إلى `github.com:443` |
| Partial download | [`partial-download/`](partial-download/) | ينزّل ملفًا واحدًا أو مجلدًا فرعيًا أو مجموعة متفرقة من المسارات دون استنساخ |

## الاستخدام

كل مهارة مستقلة بذاتها: يشرح `SKILL.md` متى ينبغي للوكيل استخدامها، ويوثّق `reference.md` نداءات الـ API وحدودها، ويضم `scripts/` المساعدات القابلة للتشغيل.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## ملاحظات

- تحتاج كلتا المهارتين إلى رمز وصول بصلاحية `repo`.
- مسار الـ API محدود المعدل (٥٠٠٠ طلب في الساعة للمستخدمين الموثّقين)؛ يوضّح `reference.md` كيفية استئناف النقل الكبير.
- يجمع هذا المستودع مستودعي المهارات المنفصلين سابقًا.

## الترخيص

MIT، راجع ملف `LICENSE` في كل مهارة.
