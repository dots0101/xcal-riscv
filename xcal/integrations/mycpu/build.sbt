ThisBuild / scalaVersion := "2.13.18"
ThisBuild / version := "0.1.0"
val chiselVersion = "7.16.0"
libraryDependencies += "org.chipsalliance" %% "chisel" % chiselVersion
addCompilerPlugin("org.chipsalliance" % "chisel-plugin" % chiselVersion cross CrossVersion.full)
scalacOptions ++= Seq("-deprecation", "-feature", "-language:reflectiveCalls", "-Xfatal-warnings")
Compile / unmanagedSources += baseDirectory.value / "vendor" / "Axi4Lite.scala"
Compile / resourceGenerators += Def.task {
  val out = (Compile / resourceManaged).value
  Seq("xc_acc_axi.sv", "xc_acc_unit.sv").map { name =>
    val dest = out / name
    val source = baseDirectory.value / ".." / ".." / "rtl" / name
    IO.copyFile(source, dest)
    dest
  }
}.taskValue
