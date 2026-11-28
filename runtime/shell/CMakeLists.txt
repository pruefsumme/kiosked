cmake_minimum_required(VERSION 3.16)
project(kiosked-shell LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_AUTOMOC ON)

find_package(Qt5 REQUIRED COMPONENTS Core Gui Qml Quick)

add_executable(kiosked-shell main.cpp)
target_link_libraries(kiosked-shell PRIVATE Qt5::Core Qt5::Gui Qt5::Qml Qt5::Quick)
install(TARGETS kiosked-shell DESTINATION bin)
