# Build an isolated, temporary iOS UI test harness. No app is distributed.
require 'xcodeproj'
File.write('Harness.swift', <<~SWIFT)
  import SwiftUI
  @main struct Harness: App {
      var body: some Scene { WindowGroup { Text("Second 121 Safari test host") } }
  }
SWIFT
project = Xcodeproj::Project.new('Touch.xcodeproj')
host = project.new_target(:application, 'Harness', :ios, '16.4')
tests = project.new_target(:ui_test_bundle, 'ShoppingUITests', :ios, '16.4')
[host, tests].each do |target|
  file = project.main_group.new_file("#{target.name}.swift")
  target.source_build_phase.add_file_reference(file)
  target.build_configurations.each do |config|
    settings = config.build_settings
    settings['SWIFT_VERSION'] = '5.0'
    settings['GENERATE_INFOPLIST_FILE'] = 'YES'
    settings['PRODUCT_BUNDLE_IDENTIFIER'] = "org.second121.testing.#{target.name}"
    settings['TARGETED_DEVICE_FAMILY'] = '1'
    settings['IPHONEOS_DEPLOYMENT_TARGET'] = '16.4'
    settings['TEST_TARGET_NAME'] = host.name if target == tests
    settings['INFOPLIST_KEY_UILaunchScreen_Generation'] = 'YES' if target == host
  end
end
tests.add_dependency(host)
project.root_object.attributes['TargetAttributes'] = { tests.uuid => { 'TestTargetID' => host.uuid } }
project.save
scheme = Xcodeproj::XCScheme.new
scheme.configure_with_targets(host, tests, launch_target: true)
scheme.save_as(project.path, 'Touch', true)
