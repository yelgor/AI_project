// A self-contained read-only study. This page never starts or polls Gazebo.
if(new URLSearchParams(location.search).get('mode')==='screen')await import('./screen.js');
else await import('./experiments.js');
