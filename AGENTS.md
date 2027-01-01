# Studio deployment

Every Studio plugin update must be published to the Studio GitHub repository
before refreshing installed copies. Publish only the reviewed Studio changes.
For plugin changes, bump both
plugin manifests, update the version test and changelog, run the tests, push
Studio and verify the remote commit.

From the game directory, refresh the Claude marketplace and update the plugin
at its installed scope. Run the documented adapter installers from the verified
Studio checkout for the project's existing providers. Preserve the project mode.
Verify the installed version, commit and generated instructions. Change generated
rules in Studio's templates and deploy them through the installers. Never push
the game's repository as part of a Studio release.
