// SPDX-License-Identifier: GPL-3.0-or-later
// Толькі для Steam 1202166. Cecil чытае метаданыя, гульня не запускаецца.
using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Security.Cryptography;
using Mono.Cecil;
using Mono.Cecil.Cil;
public static class BuildBelarusianLabels
{
    static ModuleDefinition m;
    static TypeDefinition dyn, lab;
    static MethodDefinition M(string type, string name, int argc)
    {
        return m.GetType(type).Methods.Single(x => x.Name == name && x.Parameters.Count == argc);
    }
    static FieldDefinition F(TypeDefinition t, string name)
    {
        return t.Fields.Single(f => f.Name == name);
    }
    static MethodReference Sys(string name)
    {
        return (MethodReference)m.GetMemberReferences().Single(x => x.FullName == name);
    }
    static MethodDefinition Add(TypeDefinition t, string name, TypeReference ret,
                                params TypeReference[] args)
    {
        var fn = new MethodDefinition(
            "TWAG_" + name,
            MethodAttributes.Assembly | MethodAttributes.Static | MethodAttributes.HideBySig, ret);
        foreach (var a in args)
            fn.Parameters.Add(new ParameterDefinition(a));
        t.Methods.Add(fn);
        return fn;
    }
    static Instruction At(MethodDefinition fn, string what)
    {
        return fn.Body.Instructions.Single(i => i.Operand != null &&
                                                i.Operand.ToString().EndsWith("::" + what));
    }
    static void After(MethodDefinition fn, Instruction prev, params Instruction[] list)
    {
        var il = fn.Body.GetILProcessor();
        foreach (var ins in list)
        {
            il.InsertAfter(prev, ins);
            prev = ins;
        }
    }
    static void First(MethodDefinition fn, params Instruction[] list)
    {
        var il = fn.Body.GetILProcessor();
        var first = fn.Body.Instructions[0];
        foreach (var ins in list)
            il.InsertBefore(first, ins);
    }
    static Instruction Call(MethodDefinition fn)
    {
        return Instruction.Create(OpCodes.Call, fn);
    }
    static MethodDefinition be;
    static MethodReference eq, starts, empty;
    static void Language()
    {
        dyn = m.GetType("DynamicLocalization");
        lab = m.GetType("UILabel");
        eq = Sys("System.Boolean System.String::op_Equality(System.String,System.String)");
        starts = Sys("System.Boolean System.String::StartsWith(System.String)");
        empty = Sys("System.Boolean System.String::IsNullOrEmpty(System.String)");
        var menu = M("SetupOptions", "LanguageToLocal", 1);
        menu.Body.Instructions.Single(i => i.OpCode == OpCodes.Ldstr && (string)i.Operand == "Polski")
            .Operand = "Беларуская";
        be = Add(dyn, "Belarusian", m.TypeSystem.Boolean);
        var b = be.Body.GetILProcessor();
        var off = b.Create(OpCodes.Ldc_I4_0);
        b.Emit(OpCodes.Ldsfld, F(dyn, "mInstance"));
        b.Emit(OpCodes.Brfalse, off);
        b.Emit(OpCodes.Ldsfld, F(dyn, "mInstance"));
        b.Emit(OpCodes.Ldfld, F(dyn, "mLanguage"));
        b.Emit(OpCodes.Ldstr, "Polish");
        b.Emit(OpCodes.Call, eq);
        b.Emit(OpCodes.Ret);
        b.Append(off);
        b.Emit(OpCodes.Ret);
    }
    // Англійская мова, невядомае месца або пусты слоўнік — вярнуць арыгінал.
    static MethodDefinition MakeLookup(string kind, string[] originals)
    {
        var fn = Add(dyn, kind, m.TypeSystem.String, m.TypeSystem.String);
        var b = fn.Body.GetILProcessor();
        var original = b.Create(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Call, empty);
        b.Emit(OpCodes.Brtrue, original);
        if (kind == "Banner")
        {
            b.Emit(OpCodes.Ldarg_0);
            b.Emit(OpCodes.Ldstr, "[");
            b.Emit(OpCodes.Callvirt, starts);
            b.Emit(OpCodes.Brfalse, original);
        }
        b.Emit(OpCodes.Call, be);
        b.Emit(OpCodes.Brfalse, original);
        fn.Body.InitLocals = true;
        fn.Body.Variables.Add(new VariableDefinition(m.TypeSystem.String));
        for (int j = 0; j < originals.Length; j++)
        {
            var next = b.Create(OpCodes.Nop);
            string key =
                "TWAG_" + kind + "_" + j.ToString("D2", System.Globalization.CultureInfo.InvariantCulture);
            b.Emit(OpCodes.Ldarg_0);
            b.Emit(OpCodes.Ldstr, originals[j]);
            b.Emit(OpCodes.Call, eq);
            b.Emit(OpCodes.Brfalse, next);
            b.Emit(OpCodes.Ldsfld, F(dyn, "mInstance"));
            b.Emit(OpCodes.Ldstr, key);
            b.Emit(OpCodes.Callvirt, M("DynamicLocalization", "Get", 1));
            b.Emit(OpCodes.Stloc_0);
            b.Emit(OpCodes.Ldloc_0);
            b.Emit(OpCodes.Ldstr, key);
            b.Emit(OpCodes.Call, eq);
            b.Emit(OpCodes.Brtrue, original);
            b.Emit(OpCodes.Ldloc_0);
            b.Emit(OpCodes.Ret);
            b.Append(next);
        }
        b.Append(original);
        b.Emit(OpCodes.Ret);
        return fn;
    }
    static void Map(string[] signs)
    {
        var banner = MakeLookup("Banner", signs);
        // Мяняецца толькі бачны надпіс. Ключы месцаў і аб’ектаў захоўваюцца.
        var process = M("UILabel", "ProcessText", 2);
        After(process, At(process, "get_printedText()"), Call(banner));
        var refresh = Add(lab, "RefreshSign", m.TypeSystem.Void, lab);
        var r = refresh.Body.GetILProcessor();
        var done = r.Create(OpCodes.Ret);
        r.Emit(OpCodes.Ldarg_0);
        r.Emit(OpCodes.Brfalse, done);
        r.Emit(OpCodes.Ldarg_0);
        r.Emit(OpCodes.Ldfld, F(lab, "mText"));
        r.Emit(OpCodes.Call, empty);
        r.Emit(OpCodes.Brtrue, done);
        r.Emit(OpCodes.Ldarg_0);
        r.Emit(OpCodes.Ldfld, F(lab, "mText"));
        r.Emit(OpCodes.Ldstr, "[");
        r.Emit(OpCodes.Callvirt, starts);
        r.Emit(OpCodes.Brfalse, done);
        r.Emit(OpCodes.Ldarg_0);
        r.Emit(OpCodes.Call, M("UILabel", "MarkAsChanged", 0));
        r.Emit(OpCodes.Ldarg_0);
        r.Emit(OpCodes.Call, M("UILabel", "ProcessAndRequest", 0));
        r.Append(done);
        var enable = M("UILabel", "OnEnable", 0);
        After(enable, At(enable, "OnEnable()"), Instruction.Create(OpCodes.Ldarg_0), Call(refresh));
        // Абнавіць таксама надпісы па-за іерархіяй UIRoot.
        var all = Add(lab, "RefreshSigns", m.TypeSystem.Void);
        all.Body.InitLocals = true;
        all.Body.Variables.Add(new VariableDefinition(m.TypeSystem.Int32));
        var b = all.Body.GetILProcessor();
        var field = F(lab, "mList");
        var src = M("UILabel", "OnFontChanged", 1).Body.Instructions;
        var size =
            (FieldReference)src
                .Single(i => i.OpCode == OpCodes.Ldfld && i.Operand.ToString().Contains("BetterList") &&
                             i.Operand.ToString().EndsWith("::size"))
                .Operand;
        var get =
            (MethodReference)src
                .Single(i => i.OpCode == OpCodes.Callvirt && i.Operand.ToString().Contains("BetterList") &&
                             i.Operand.ToString().Contains("::get_Item("))
                .Operand;
        var check = b.Create(OpCodes.Ldloc_0);
        var loop = b.Create(OpCodes.Ldsfld, field);
        var end = b.Create(OpCodes.Ret);
        b.Emit(OpCodes.Ldsfld, field);
        b.Emit(OpCodes.Brfalse, end);
        b.Emit(OpCodes.Ldc_I4_0);
        b.Emit(OpCodes.Stloc_0);
        b.Emit(OpCodes.Br, check);
        b.Append(loop);
        b.Emit(OpCodes.Ldloc_0);
        b.Emit(OpCodes.Callvirt, get);
        b.Emit(OpCodes.Call, refresh);
        b.Emit(OpCodes.Ldloc_0);
        b.Emit(OpCodes.Ldc_I4_1);
        b.Emit(OpCodes.Add);
        b.Emit(OpCodes.Stloc_0);
        b.Append(check);
        b.Emit(OpCodes.Ldsfld, field);
        b.Emit(OpCodes.Ldfld, size);
        b.Emit(OpCodes.Blt, loop);
        b.Append(end);
        First(M("DynamicLocalization", "Submit", 0), Call(all));
    }
    static void Quests(string[] names)
    {
        var full = M("UIQuest", "Init", 1);
        var mini = M("InventoryQuest", "renderQuest", 1);
        After(full, At(full, "locationCondition"), Call(MakeLookup("Place", names)));
        After(mini, At(mini, "locationCondition"), Call(MakeLookup("Direction", names)));
        var sub = M("InventorySubQuest", "render", 1);
        var brief = Add(dyn, "Support", m.TypeSystem.String, m.TypeSystem.String, m.GetType("SideQuest"));
        var b = brief.Body.GetILProcessor();
        var keep = b.Create(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldarg_1);
        b.Emit(OpCodes.Isinst, m.GetType("SupportQuest"));
        b.Emit(OpCodes.Brfalse, keep);
        b.Emit(OpCodes.Call, be);
        b.Emit(OpCodes.Brfalse, keep);
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldstr, "Выдаткаваць");
        b.Emit(OpCodes.Call, eq);
        b.Emit(OpCodes.Brfalse, keep);
        b.Emit(OpCodes.Ldstr, "");
        b.Emit(OpCodes.Ret);
        b.Append(keep);
        b.Emit(OpCodes.Ret);
        var localize = At(sub, "shortBody").Next;
        if (!localize.Operand.ToString().Contains("DynamicLocalization::Localize"))
            throw new InvalidDataException();
        After(sub, localize, Instruction.Create(OpCodes.Ldarg_1), Call(brief));
        var large = M("UISubQuest", "render", 2);
        var fmt = large.Body.Instructions.Single(i => i.OpCode == OpCodes.Ldstr &&
                                                      (string)i.Operand == " {0}{1}.");
        var vp = Add(dyn, "Points", m.TypeSystem.String, m.TypeSystem.String);
        b = vp.Body.GetILProcessor();
        keep = b.Create(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Call, be);
        b.Emit(OpCodes.Brfalse, keep);
        b.Emit(OpCodes.Ldstr, " {0} {1}.");
        b.Emit(OpCodes.Ret);
        b.Append(keep);
        b.Emit(OpCodes.Ret);
        After(large, fmt, Call(vp));
    }
    // Толькі для навучальных відэа з меню, перад іх уключэннем.
    // SetupVideo.Awake можа яшчэ не спрацаваць.
    static void TutorialCaptions()
    {
        var video = m.GetType("SetupVideo");
        var sub = m.GetType("SrtSubtitles");
        var item = M("SetupVideoTutorial", "OnItem", 1);
        var flag = At(item, "Play(System.String,System.Action,System.Boolean)").Previous;
        if (flag.OpCode != OpCodes.Ldc_I4_0)
            throw new InvalidDataException("Нечаканае значэнне сцяга відэа");
        flag.OpCode = OpCodes.Call;
        flag.Operand = be;
        var display = M("SetupVideo", "DisplayVideo", 4);
        var get = (MethodReference)M("SetupVideo", "Awake", 0)
                      .Body.Instructions
                      .Single(i => i.Operand != null &&
                                   i.Operand.ToString().Contains("::GetComponent<SrtSubtitles>"))
                      .Operand;
        var active =
            (MethodReference)At(display, "SetActive(UnityEngine.GameObject,System.Boolean)").Operand;
        var subs = F(video, "srtSubtitles");
        var label = F(sub, "label");
        var attach = Add(video, "CaptionClock", m.TypeSystem.Void, video);
        var b = attach.Body.GetILProcessor();
        var end = b.Create(OpCodes.Ret);
        var eqNull =
            Sys("System.Boolean UnityEngine.Object::op_Equality(UnityEngine.Object,UnityEngine.Object)");
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Call, get);
        b.Emit(OpCodes.Stfld, subs);
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldfld, subs);
        b.Emit(OpCodes.Ldnull);
        b.Emit(OpCodes.Call, eqNull);
        b.Emit(OpCodes.Brtrue, end);
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldfld, subs);
        b.Emit(OpCodes.Ldfld, label);
        b.Emit(OpCodes.Ldnull);
        b.Emit(OpCodes.Call, eqNull);
        b.Emit(OpCodes.Brtrue, end);
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldfld, subs);
        b.Emit(OpCodes.Callvirt, M("SrtSubtitles", "Clear", 0));
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldfld, subs);
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldftn, M("SetupVideo", "playPosition", 0));
        b.Emit(OpCodes.Newobj, M("SrtSubtitles/PlayPosition", ".ctor", 2));
        b.Emit(OpCodes.Stfld, F(sub, "playPosition"));
        b.Emit(OpCodes.Ldarg_0);
        b.Emit(OpCodes.Ldfld, subs);
        b.Emit(OpCodes.Ldfld, label);
        b.Emit(OpCodes.Callvirt, Sys("UnityEngine.GameObject UnityEngine.Component::get_gameObject()"));
        b.Emit(OpCodes.Ldc_I4_1);
        b.Emit(OpCodes.Call, active);
        b.Append(end);
        var guard = display.Body.Instructions
                        .Single(i => i.OpCode == OpCodes.Ldarg_S && i.Operand == display.Parameters[3])
                        .Next;
        if (guard.OpCode != OpCodes.Brfalse)
            throw new InvalidDataException("Няма праверкі субтытраў");
        After(display, guard, Instruction.Create(OpCodes.Ldarg_0), Call(attach));
        // Аддзяліць пусты радок. Улічыць апошні субтытр без пустога радка ў канцы.
        var re = M("SrtSubtitles", ".cctor", 0).Body.Instructions.Single(i => i.OpCode == OpCodes.Ldstr);
        string orig = (string)re.Operand, tail = @"(?<text>[\s\S]*?\r?\n\r?\n)";
        if (!orig.EndsWith(tail))
            throw new InvalidDataException("Невядомы шаблон SRT");
        re.Operand =
            orig.Substring(0, orig.Length - tail.Length) + @"(?<text>[\s\S]*?)(?:\r?\n\r?\n|\r?\n?\z)";
    }
    public static void Main(string[] args)
    {
        if (args.Length != 2 || File.Exists(args[1]))
            throw new InvalidDataException();
        byte[] data = File.ReadAllBytes(args[0]);
        if (BitConverter.ToString(SHA256.Create().ComputeHash(data)).Replace("-", "").ToLowerInvariant() !=
            "24c2222556be105e634d8bff6f75c910df07b9f2271f38a9d33e94bc416deb6e")
            throw new InvalidDataException("Патрэбная зборка Steam 1202166");
        string[] places = { "Ard Carraigh", "Brokilon", "Cintra",      "Dol Blathanna", "Duén Canell",
                            "Ellander",     "Jaruga",   "Kaer Morhen", "Mahakam",       "Maribor",
                            "Novigrad",     "Oxenfurt", "Rivia",       "Shaerrawedd",   "Tretogor",
                            "Vengerberg",   "Wyzima" };
        string[] banners = { "[Gray]  ARD CARRAIGH  [Gray]", "[Blue]  BROKILON  [Blue]",
                             "[Yellow]  CINTRA  [Yellow]",   "[Violet]DOL BLATHANNA[Violet]",
                             "[Blue]  DUÉN CANELL  [Blue]",  "[Violet]  ELLANDER  [Violet]",
                             "[Yellow]  JARUGA  [Yellow]",   "[Gray]  KAER MORHEN  [Gray]",
                             "[Green]  MAHAKAM  [Green]",    "[Yellow]  MARIBOR  [Yellow]",
                             "[Red]  NOVIGRAD  [Red]",       "[Red]  OXENFURT  [Red]",
                             "[Green]  RIVIA  [Green]",      "[Violet]  SHAERRAWEDD  [Violet]",
                             "[Gray]  TRETOGOR  [Gray]",     "[Green]  VENGERBERG  [Green]",
                             "[Red]  WYZIMA  [Red]" };
        using (m = ModuleDefinition.ReadModule(new MemoryStream(data)))
        {
            if (m.Assembly.Name.HasPublicKey)
                throw new InvalidDataException("Нечаканая версія бібліятэкі");
            Language();
            Map(banners);
            Quests(places);
            TutorialCaptions();
            m.Write(args[1]);
        }
    }
}
