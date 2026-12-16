// Checks an extension catalogue with QuPath's own extension manager, the code behind Extensions > Manage extensions.
// Run by tests/catalog_qupath_check.sh (QuPath's "script" command, no window), which serves the catalogue over http on this
// machine and sets the variables below. With the release NEW and the newest compatible release before it, PREV:
//   1. QuPath reads the catalogue, finds the extension and preselects NEW in its install dialog;
//   2. it installs PREV from a catalogue without NEW (downloading the jar from main_url);
//   3. after a restart, with NEW in the catalogue, it still knows PREV is installed and offers the update PREV -> NEW;
//   4. it installs NEW, and after another restart knows NEW is installed and offers no update.
// Without a PREV (the first release), steps 2 and 3 install NEW directly. Prints "CATALOG CHECK OK" when every check passes.
//   LC_CAT_SERVED   folder served at LC_CAT_URL       LC_CAT_URL        http://127.0.0.1:<port>
//   LC_CAT_FILE     the catalogue to check            LC_CAT_EXTENSION  extension name     LC_CAT_RELEASE  NEW
//   LC_CAT_SHA256   optional: SHA-256 the installed jar of NEW must have
import com.google.gson.GsonBuilder
import com.google.gson.JsonParser
import javafx.beans.property.SimpleObjectProperty
import qupath.ext.extensionmanager.core.ExtensionCatalogManager
import qupath.ext.extensionmanager.core.Version as EmVersion
import qupath.ext.extensionmanager.core.catalog.Catalog
import qupath.ext.extensionmanager.core.model.CatalogModelFetcher
import qupath.lib.common.GeneralTools

import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.Paths
import java.security.MessageDigest

def env = { String name -> System.getenv(name) ?: { throw new IllegalArgumentException("set $name") }() }
def served = Paths.get(env('LC_CAT_SERVED')).resolve('catalog.json')
def raw = URI.create(env('LC_CAT_URL') + '/catalog.json')
def candidateText = new File(env('LC_CAT_FILE')).getText('UTF-8')
def extName = env('LC_CAT_EXTENSION')
def newName = env('LC_CAT_RELEASE')
def expectedSha = System.getenv('LC_CAT_SHA256')
def qupathVersion = 'v' + GeneralTools.getVersion()   // what QuPath gives its extension manager
def pageUri = URI.create('https://github.com/example/catalog')   // the catalogue's page: only stored
def failures = 0
def check = { boolean ok, String what -> println((ok ? 'PASS ' : 'FAIL ') + what); if (!ok) failures++; ok }

// the catalogue as it was before NEW was added (QuPath has Gson, not groovy-json)
def candidate = JsonParser.parseString(candidateText)
def before = candidate.deepCopy()
before.getAsJsonArray('extensions').find { it.getAsJsonObject().get('name').asString == extName }?.getAsJsonObject()
        ?.getAsJsonArray('releases')?.asList()?.removeIf { it.getAsJsonObject().get('name').asString == newName }
def gson = new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create()
def serve = { obj -> Files.writeString(served, gson.toJson(obj)) }
def dir = Files.createTempDirectory('lc-catalog-check')
def manager = { new ExtensionCatalogManager(new SimpleObjectProperty<Path>(dir), getClass().classLoader, qupathVersion, []) }
def sha256 = { Path p -> MessageDigest.getInstance('SHA-256').digest(Files.readAllBytes(p)).encodeHex().toString() }
def jarNames = { ExtensionCatalogManager m -> m.getCatalogManagedInstalledJars().collect { it.fileName.toString() }.sort() }
def fileOf = { release -> release.mainUrl.path.tokenize('/').last() }

println "QuPath $qupathVersion, catalogue ${env('LC_CAT_FILE')}, $extName $newName"
try {
    // 1. reading the catalogue
    serve(candidate)
    def model = CatalogModelFetcher.getCatalog(raw).get()
    def ext = new Catalog(model, pageUri, raw, true).getExtensions().get().find { it.name == extName }
    if (!check(ext != null, "QuPath reads the catalogue and finds $extName")) { throw new IllegalStateException('stop') }
    model.extensions().find { it.name() == extName }.releases().each { r ->
        check(new EmVersion(r.name()).toString() == r.name(), "QuPath keeps the release name ${r.name()} as written (it records installs by it)")
    }
    def version = new EmVersion(qupathVersion)
    def compatible = ext.releases.findAll { it.isCompatible(version) }
    def newRelease = compatible.find { it.version.toString() == newName }
    check(compatible && compatible[0].version.toString() == newName, "the install dialog preselects $newName (the first compatible release)")
    if (!check(newRelease != null, "$newName is offered for QuPath $qupathVersion")) { throw new IllegalStateException('stop') }
    def prev = compatible.findAll { it.version.compareTo(new EmVersion(newName)) < 0 }.max { a, b -> a.version.compareTo(b.version) }
    def startName = prev?.version?.toString() ?: newName
    println "release installed first: $startName" + (prev ? '' : ' (no earlier compatible release)')

    // 2. installing the earlier release from the catalogue as it was before NEW was added
    serve(prev ? before : candidate)
    def m1 = manager()
    def cat1 = new Catalog(CatalogModelFetcher.getCatalog(raw).get(), pageUri, raw, true)
    m1.addCatalog(cat1)
    def e1 = cat1.getExtensions().get().find { it.name == extName }
    def r1 = e1.releases.find { it.version.toString() == startName }
    m1.installOrUpdateExtension(cat1, e1, r1, false, { p -> }, { s, f -> })
    check(jarNames(m1) == [fileOf(r1)], "installing $startName downloads ${fileOf(r1)} (installed: ${jarNames(m1)})")
    m1.close()

    // 3. QuPath restarts; the catalogue now has NEW
    serve(candidate)
    def m2 = manager()
    def cat2 = m2.getCatalogs().find { it.name == model.name() }
    def e2 = cat2.getExtensions().get().find { it.name == extName }
    check(e2.installedRelease.value.map { it.version.toString() }.orElse('none') == startName,
            "after a restart QuPath still knows $startName is installed")
    def updates = m2.getAvailableUpdates().get()
    if (prev) {
        check(updates.size() == 1 && updates[0].extensionName() == extName && updates[0].currentVersion().toString() == startName
                && updates[0].newVersion().toString() == newName, "QuPath offers the update $startName -> $newName (offers: $updates)")
        m2.installOrUpdateExtension(cat2, e2, e2.releases.find { it.version.toString() == newName }, false, { p -> }, { s, f -> })
        check(jarNames(m2) == [fileOf(newRelease)], "updating installs ${fileOf(newRelease)} and removes ${fileOf(r1)} (installed: ${jarNames(m2)})")
    } else {
        check(updates.isEmpty(), "no update offered for the only release (offers: $updates)")
    }
    m2.close()

    // 4. QuPath restarts again
    def m3 = manager()
    def e3 = m3.getCatalogs().find { it.name == model.name() }.getExtensions().get().find { it.name == extName }
    check(e3.installedRelease.value.map { it.version.toString() }.orElse('none') == newName, "after a restart QuPath knows $newName is installed")
    check(m3.getAvailableUpdates().get().isEmpty(), 'and offers no update')
    def jar = m3.getCatalogManagedInstalledJars().find { it.fileName.toString() == fileOf(newRelease) }
    if (expectedSha) {
        check(jar != null && sha256(jar) == expectedSha.toLowerCase(), "the installed jar has the release's SHA-256 $expectedSha")
    }
    m3.close()
} catch (Throwable t) {
    if (t.message != 'stop') { failures++; println "FAIL ${t.class.simpleName}: ${t.message}"; t.printStackTrace(System.out) }
} finally {
    dir.toFile().deleteDir()
}
println(failures == 0 ? 'CATALOG CHECK OK' : "CATALOG CHECK FAILED ($failures)")
