using System;
using System.IO;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;

class Program
{
    static int Main(string[] args)
    {
        if (args.Length < 2)
        {
            Console.WriteLine("usage: FishPatch <in.dll> <out.dll>");
            return 2;
        }
        var resolver = new DefaultAssemblyResolver();
        string here = AppContext.BaseDirectory;
        string bundle = Path.GetFullPath(Path.Combine(here, "..", "..", "..", "fishstrap_bundle"));
        if (Directory.Exists(bundle)) resolver.AddSearchDirectory(bundle);
        string shared = @"C:\Program Files\dotnet\shared";
        if (Directory.Exists(shared))
        {
            foreach (var kind in Directory.GetDirectories(shared))
            {
                foreach (var ver in Directory.GetDirectories(kind).OrderByDescending(x => x))
                {
                    resolver.AddSearchDirectory(ver);
                }
            }
        }
        var rp = new ReaderParameters { AssemblyResolver = resolver, InMemory = true };
        var asm = AssemblyDefinition.ReadAssembly(args[0], rp);
        var mod = asm.MainModule;
        TypeDefinition target = null;
        foreach (var t in mod.Types)
        {
            if (t.FullName == "Bloxstrap.Models.APIs.Roblox.AuthenticatedUser") target = t;
        }
        if (target == null)
        {
            Console.WriteLine("AuthenticatedUser type not found");
            return 3;
        }
        bool changed = false;
        var i64 = mod.TypeSystem.Int64;
        foreach (var p in target.Properties)
        {
            if (p.Name == "Id" && p.PropertyType.FullName == "System.Int32")
            {
                p.PropertyType = i64;
                changed = true;
                Console.WriteLine("property Id -> Int64");
            }
        }
        foreach (var f in target.Fields)
        {
            if (f.Name == "<Id>k__BackingField" && f.FieldType.FullName == "System.Int32")
            {
                f.FieldType = i64;
                changed = true;
                Console.WriteLine("field <Id>k__BackingField -> Int64");
            }
        }
        foreach (var m in target.Methods)
        {
            if (m.Name == "get_Id" && m.ReturnType.FullName == "System.Int32")
            {
                m.ReturnType = i64;
                changed = true;
                Console.WriteLine("get_Id return -> Int64");
            }
            if (m.Name == "set_Id" && m.Parameters.Count == 1 && m.Parameters[0].ParameterType.FullName == "System.Int32")
            {
                m.Parameters[0].ParameterType = i64;
                changed = true;
                Console.WriteLine("set_Id param -> Int64");
            }
        }
        foreach (var t in mod.GetTypes())
        {
            foreach (var m in t.Methods)
            {
                if (!m.HasBody) continue;
                foreach (var ins in m.Body.Instructions)
                {
                    if (ins.Operand is MethodReference mr && mr.DeclaringType != null
                        && mr.DeclaringType.FullName == "Bloxstrap.Models.APIs.Roblox.AuthenticatedUser")
                    {
                        if (mr.Name == "get_Id" && mr.ReturnType.FullName == "System.Int32")
                        {
                            mr.ReturnType = i64;
                            changed = true;
                            Console.WriteLine("call get_Id in " + t.FullName + "." + m.Name + " -> Int64");
                        }
                        if (mr.Name == "set_Id" && mr.Parameters.Count == 1 && mr.Parameters[0].ParameterType.FullName == "System.Int32")
                        {
                            mr.Parameters[0].ParameterType = i64;
                            changed = true;
                            Console.WriteLine("call set_Id in " + t.FullName + "." + m.Name + " -> Int64");
                        }
                    }
                }
            }
        }
        if (!changed)
        {
            Console.WriteLine("nothing changed");
            return 4;
        }
        asm.Write(args[1]);
        Console.WriteLine("wrote " + args[1]);
        return 0;
    }
}
